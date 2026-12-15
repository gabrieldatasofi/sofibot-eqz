"""Code written straight into reports/ (a developer or their AI) also waits for a reviewer."""
import json

import pytest

from sofibot_eqz import cli, drafts, projects
from test_projects import WRITES_REPORT, make_project


@pytest.fixture
def root(folders, monkeypatch):
    monkeypatch.setenv("SOFIBOT_AUTH", "local")
    (folders / "reports" / "gold_schema.json").write_text(json.dumps(
        {"schema": "gold", "tables": {"gold.month_store": {"columns": []}}}))
    return folders


def write(root, marker, slug="demo"):
    (root / "reports" / slug / "generate.py").write_text(WRITES_REPORT.format(marker=marker))


def test_new_code_is_built_only_after_a_reviewer_publishes_it(root):
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    with pytest.raises(projects.NeedsReview):
        projects.build("demo")
    draft, = drafts.list_drafts()
    assert draft["status"] == "submitted" and draft["submitted_by"] == drafts.FOLDER
    assert drafts.collect() == [] and len(drafts.history("demo")) == 1  # sent once
    drafts.publish("demo", actor="rita@empresa.test", own_review=False)
    assert drafts.review_state("demo") is None
    assert (projects.build("demo") / "index.html").read_text() == "v1"


def test_a_change_needs_a_new_review_and_keeps_the_published_report(root):
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    drafts.collect()
    drafts.publish("demo", actor="rita@empresa.test")
    projects.build("demo")
    write(root, "v2")
    with pytest.raises(projects.NeedsReview):
        projects.build("demo")
    assert (root / "output" / "demo" / "index.html").read_text() == "v1"
    assert "v2" in drafts.read_file("demo", "generate.py")["content"]
    write(root, "v3")  # changed after the reviewer opened it: they must see v3 first
    with pytest.raises(drafts.DraftError, match="ha cambiado"):
        drafts.publish("demo", actor="rita@empresa.test")
    drafts.collect()
    drafts.publish("demo", actor="rita@empresa.test")
    assert (projects.build("demo") / "index.html").read_text() == "v3"


def test_rejected_code_waits_until_it_changes(root):
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    drafts.collect()
    drafts.reject("demo", "Usa meses completos")
    drafts.collect()
    assert drafts.review_state("demo") == "rejected"
    write(root, "v2")
    drafts.collect()
    assert drafts.review_state("demo") == "submitted"


def test_reports_in_use_before_this_check_stay_approved(root):
    make_project(root, "viejo", WRITES_REPORT.format(marker="v1"))
    (root / "output" / "viejo").mkdir(parents=True)
    make_project(root, "nuevo", WRITES_REPORT.format(marker="v1"))
    drafts.collect()
    assert drafts.review_state("viejo") is None and drafts.review_state("nuevo") == "submitted"


def test_somebody_elses_unfinished_draft_is_never_replaced(root):
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    drafts.collect()
    drafts.publish("demo", actor="rita@empresa.test")
    drafts.delete_draft("demo")
    drafts.create_draft("demo", from_report=True, actor="ana@empresa.test")
    write(root, "v2")
    assert drafts.collect() == ["demo"]
    assert drafts.draft_status("demo")["created_by"] == "ana@empresa.test"


def test_other_files_count_and_are_named_to_the_reviewer(root):
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    (root / "reports" / "demo" / "extra").mkdir()
    (root / "reports" / "demo" / "extra" / "ayuda.py").write_text("X = 1")
    drafts.collect()
    assert drafts.draft_status("demo")["other_files"] == ["extra/ayuda.py"]
    drafts.publish("demo", actor="rita@empresa.test")
    (root / "reports" / "demo" / "extra" / "ayuda.py").write_text("X = 2")
    assert drafts.review_state("demo") == "submitted"


def test_without_people_signing_in_there_is_no_review(root, monkeypatch):
    monkeypatch.setenv("SOFIBOT_AUTH", "none")
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    assert projects.build("demo") and drafts.collect() == [] and drafts.list_drafts() == []


def test_command_line_build_says_what_is_missing(root, capsys):
    make_project(root, "demo", WRITES_REPORT.format(marker="v1"))
    assert cli.main(["build", "demo"]) == 1
    assert "sofibot publish demo" in capsys.readouterr().err
    assert cli.main(["build", "--all"]) == 0
    assert cli.main(["publish", "demo"]) == 0 and cli.main(["build", "demo"]) == 0
