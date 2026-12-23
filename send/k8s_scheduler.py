"""
DEPRECATED entry point — kept so the existing ``Dockerfile.scheduler`` /
root ``scheduler-deployment.yaml`` keep working without a rebuild rename.

The real scheduler now lives at :mod:`cmds.scheduler.main`. That module
drives the full :class:`engine.SchedulerEngine` which selects its policy
via the ``TS_POLICY`` env var (``adaptive`` by default in
``scheduler-deployment.yaml``).

What changes vs the old in-file scheduler:

* Uses :class:`services.policy.AdaptivePolicy` — ECT + UCB + thermal +
  HEFT upward-rank ordering + CFS vruntime fairness + gang atomicity
  + preemption + defrag — instead of the legacy 8-factor weighted
  scorer that was hardcoded here.
* Reads CPU temperatures from the ``ts.io/cpu-temp-c`` node annotation
  written by the ``ts-thermal`` DaemonSet (see ``images/thermal/``).
* Driven by :class:`engine.SchedulerEngine.run_tick` on a fixed cadence
  rather than reacting one-pod-at-a-time, so the policy can see the
  full pending set when making decisions.
"""

from cmds.scheduler.main import main

if __name__ == "__main__":
    main()
