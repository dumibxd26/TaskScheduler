"""REST client that never needs a kubeconfig."""

import argparse
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

import requests

from .validation import PRIORITIES, check_name


def parser():
    cli = argparse.ArgumentParser(description="TaskScheduler · TS_API_URL and TS_API_TOKEN")
    commands = cli.add_subparsers(required=True, dest="command")
    for command in ("templates", "list", "network", "history", "session"):
        commands.add_parser(command)
    for command in ("validate", "submit"):
        commands.add_parser(command).add_argument("file", type=Path)
    upload = commands.add_parser("upload")
    upload.add_argument("name")
    upload.add_argument("file", type=Path)
    for command in ("get", "watch", "update", "pause", "resume", "cancel", "decisions", "logs", "results"):
        sub = commands.add_parser(command)
        sub.add_argument("name")
        if command in ("logs", "results"):
            sub.add_argument("task")
        if command == "update":
            sub.add_argument("--priority", choices=PRIORITIES)
            sub.add_argument("--deadline-seconds", type=int, dest="deadlineSeconds")
            sub.add_argument("--weight", type=int)
        if command == "cancel":
            sub.add_argument("--yes", required=True, action="store_true", help="delete this Workflow and its pods")
    return cli


def run(args, api):
    command = args.command
    if command in ("validate", "submit"):
        return api("POST", "workflows" if command == "submit" else command,
                   data=args.file.read_bytes(), headers={"Content-Type": "application/yaml"})
    if not hasattr(args, "name"):
        return api("GET", "workflows" if command == "list" else command)
    path = "workflows/" + check_name(args.name)
    if command in ("logs", "results"):
        return api("GET", f"{path}/tasks/{check_name(args.task)}/{command}")
    if command == "decisions":
        return api("GET", path + "/decisions")
    instance = api("GET", path)
    identity = {"X-Workflow-UID": instance["metadata"]["uid"]}
    if command == "upload":
        with args.file.open("rb") as stream:
            return api("PUT", path + "/input", data=stream,
                       headers={**identity, "Content-Type": "application/octet-stream"})
    if command == "get":
        return instance
    if command == "watch":
        while True:
            status = instance.get("status", {})
            print(json.dumps({"priority": instance["spec"].get("priority", "BATCH"),
                              "paused": instance["spec"].get("paused", False), "status": status}), flush=True)
            if status.get("state") in ("FINISHED", "FAILED"):
                return
            time.sleep(4)
            instance = api("GET", path, headers=identity)
    if command == "cancel":
        return api("DELETE", path, headers=identity)
    if command in ("pause", "resume"):
        changes = {"paused": command == "pause"}
    else:
        changes = {k: getattr(args, k) for k in ("priority", "weight", "deadlineSeconds")
                   if getattr(args, k) is not None}
        if not changes:
            raise ValueError("Specify --priority, --weight or --deadline-seconds.")
    return api("PATCH", path, headers=identity, json=changes)


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    base = os.environ.get("TS_API_URL", "http://127.0.0.1:8080").rstrip("/")
    token = os.environ.get("TS_API_TOKEN")
    if not token:
        cli.error("Set TS_API_TOKEN to a dashboard token.")
    location = urlsplit(base)
    if (not location.hostname or location.username or location.query or location.fragment or
            not (location.scheme == "https" or (location.scheme == "http" and
                 location.hostname in {"127.0.0.1", "localhost", "::1"}))):
        cli.error("Use an HTTPS TS_API_URL or port-forward to localhost.")

    def api(method, path, **kwargs):
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = "Bearer " + token
        response = requests.request(method, f"{base}/api/v1/{path}", timeout=30,
                                    headers=headers, allow_redirects=False, **kwargs)
        if response.status_code == 202:
            return {"deletionRequested": True}
        if not 200 <= response.status_code < 300:
            raise ValueError(response.json().get("error", "API request failed."))
        return response.json()

    try:
        data = run(args, api)
        if data is not None:
            print(json.dumps(data, indent=2))
    except requests.RequestException:
        print("Dashboard request failed. Check the URL and server availability.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
