"""Generate the TaskScheduler thesis presentation (PPTX)."""

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN


SLIDES = [
    {
        "title": "Tasks Scheduling in Distributed Systems",
        "subtitle": (
            "Master Thesis Project\n"
            "Bogdan Dumitrescu\n"
            "Thesis advisor: Dr. Radu-Ioan Ciobanu"
        ),
        "layout": "title",
    },
    {
        "title": "Initial Idea",
        "bullets": [
            "Build a workflow scheduler for Kubernetes.",
            "Target small, heterogeneous clusters.",
            "Make placement more than a simple Pod fit check.",
            "Use workflow structure, node differences and live signals.",
        ],
    },
    {
        "title": "Main Concerns",
        "bullets": [
            "Nodes are not equal: CPU, memory and I/O differ.",
            "Tasks have different resource profiles.",
            "Parent outputs may live on another node.",
            "Network speed between nodes is not uniform.",
            "Nodes can get hot or fail temporarily.",
            "Default Kubernetes scheduler ignores the DAG.",
        ],
    },
    {
        "title": "Desired Cluster Architecture",
        "bullets": [
            "Kubernetes cluster with CPU, MEM and I/O oriented nodes.",
            "Mixed architectures supported (amd64 and arm64).",
            "Workflow and TaskTemplate Custom Resources for users.",
            "Controller turns Workflows into Pods.",
            "Custom scheduler chooses the node for each Pod.",
            "DaemonSets: file server, bandwidth probe, thermal sensor.",
        ],
    },
    {
        "title": "Cluster Architecture (diagram)",
        "image": r"C:\work_proj\TaskScheduler\thesis\cluster_architecture.png",
        "bullets": [
            "Client submits a Workflow CR to the Kubernetes API.",
            "ts-controller watches Workflows and creates Pods.",
            "ts-scheduler watches Pods and binds them to nodes.",
            "DaemonSets publish telemetry into Node annotations.",
            "Task Pods exchange bulk data via ts-fileserver (Channel B).",
        ],
    },
    {
        "title": "Use Cases",
        "bullets": [
            "Small research and lab clusters.",
            "Home or small-office Kubernetes setups.",
            "Data-processing workflows with task dependencies.",
            "Mixes of CPU, memory and I/O bound tasks.",
            "Repeated workflows where the scheduler can learn.",
        ],
    },
    {
        "title": "Concerns We Solve",
        "bullets": [
            "TaskTemplate describes task needs once.",
            "Workflow describes the DAG and dependencies.",
            "Producer-local data plane removes shared FS assumption.",
            "Bandwidth probe measures the real transfer path.",
            "Profile store learns task behavior per node.",
            "Thermal and failure signals avoid bad placements.",
        ],
    },
    {
        "title": "Phases 0 to 2",
        "bullets": [
            "Phase 0: discrete-event simulator with 8-factor scorer.",
            "Phase 1: first live scheduler on a single-host kind cluster.",
            "Phase 1 result: custom Pod binding and persistence worked.",
            "Phase 1 limit: workflow logic still lived outside the cluster.",
            "Phase 2: split scheduler engine from placement policy.",
        ],
    },
    {
        "title": "Phases 3 to 6",
        "bullets": [
            "Phase 3: producer-local data plane over HTTP.",
            "Phase 4: Workflow and TaskTemplate CRDs + in-cluster controller.",
            "Phase 4 result: workflows became plain Kubernetes YAML.",
            "Phase 5: bandwidth and thermal telemetry DaemonSets.",
            "Phase 6: live scheduler switched to the adaptive policy.",
        ],
    },
    {
        "title": "Results",
        "bullets": [
            "System runs end to end on a kind pilot cluster.",
            "Workflows are submitted with kubectl apply.",
            "Controller expands DAGs into Pods.",
            "Scheduler binds Pending Pods to selected nodes.",
            "Parent outputs flow to children (local or via HTTP).",
            "Scheduler learns task-to-node preferences after a few runs.",
            "Failure history steers tasks away from bad nodes.",
        ],
    },
    {
        "title": "Further Work",
        "bullets": [
            "Full evaluation on the two-host k3s cluster.",
            "Larger workloads and confidence intervals.",
            "External benchmark workflows (Pegasus, CyberShake).",
            "Live preemption and checkpoint-based recovery.",
            "Energy-aware and cost-aware scoring.",
            "Better learned runtime estimators.",
        ],
    },
]


def add_title_slide(prs, title, subtitle):
    layout = prs.slide_layouts[0]
    slide = prs.slides.add_slide(layout)
    slide.shapes.title.text = title
    slide.placeholders[1].text = subtitle

    tf = slide.shapes.title.text_frame
    for p in tf.paragraphs:
        for run in p.runs:
            run.font.size = Pt(40)
            run.font.bold = True
            run.font.color.rgb = RGBColor(20, 20, 60)

    sub_tf = slide.placeholders[1].text_frame
    for p in sub_tf.paragraphs:
        for run in p.runs:
            run.font.size = Pt(20)
            run.font.color.rgb = RGBColor(60, 60, 60)


def add_bullet_slide(prs, title, bullets):
    layout = prs.slide_layouts[1]  # Title and Content
    slide = prs.slides.add_slide(layout)
    slide.shapes.title.text = title

    title_tf = slide.shapes.title.text_frame
    for run in title_tf.paragraphs[0].runs:
        run.font.size = Pt(32)
        run.font.bold = True
        run.font.color.rgb = RGBColor(20, 20, 60)

    body = slide.placeholders[1].text_frame
    body.text = bullets[0]
    body.paragraphs[0].font.size = Pt(20)
    body.paragraphs[0].font.color.rgb = RGBColor(30, 30, 30)

    for bullet in bullets[1:]:
        p = body.add_paragraph()
        p.text = bullet
        p.level = 0
        p.font.size = Pt(20)
        p.font.color.rgb = RGBColor(30, 30, 30)


def add_image_slide(prs, title, image_path, bullets):
    """Title slide with an image on the left and short bullets on the right."""
    layout = prs.slide_layouts[5]  # Title Only
    slide = prs.slides.add_slide(layout)
    slide.shapes.title.text = title
    for run in slide.shapes.title.text_frame.paragraphs[0].runs:
        run.font.size = Pt(28)
        run.font.bold = True
        run.font.color.rgb = RGBColor(20, 20, 60)

    # Image on the left, ~ 7.6" wide
    slide.shapes.add_picture(
        image_path, Inches(0.3), Inches(1.3),
        width=Inches(7.8), height=Inches(5.4),
    )

    # Bullets on the right
    tb = slide.shapes.add_textbox(Inches(8.3), Inches(1.4),
                                  Inches(4.8), Inches(5.5))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.text = bullets[0]
    tf.paragraphs[0].font.size = Pt(16)
    tf.paragraphs[0].font.color.rgb = RGBColor(30, 30, 30)
    for bullet in bullets[1:]:
        p = tf.add_paragraph()
        p.text = bullet
        p.font.size = Pt(16)
        p.font.color.rgb = RGBColor(30, 30, 30)


def main():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for spec in SLIDES:
        if spec.get("layout") == "title":
            add_title_slide(prs, spec["title"], spec["subtitle"])
        elif spec.get("image"):
            add_image_slide(prs, spec["title"], spec["image"], spec["bullets"])
        else:
            add_bullet_slide(prs, spec["title"], spec["bullets"])

    out = r"C:\work_proj\TaskScheduler\thesis\TaskScheduler_presentation.pptx"
    prs.save(out)
    print(f"Saved {out} ({len(prs.slides)} slides).")


if __name__ == "__main__":
    main()
