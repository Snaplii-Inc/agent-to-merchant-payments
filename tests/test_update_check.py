"""`snaplii update --check` is how an agent learns that a newer version is out.

The update notice is printed on an interactive terminal only, so an agent never saw it, and
`snaplii update` installs as it checks. The check asks PyPI now, installs nothing, never reads
"no answer" as "up to date", and says how this install is updated."""
import json
import time
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

from snaplii import cli, guide, version_check
from snaplii.config_store import ConfigStore

ROOT = Path(__file__).resolve().parents[1]
PYPI = "https://pypi.org/pypi/snaplii-cli/json"


@pytest.fixture
def check(tmp_path, monkeypatch, httpx_mock):
    """Run `snaplii update --check` as version 1.0.0, with PyPI answering `latest`."""
    monkeypatch.setenv("SNAPLII_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setattr(cli, "_VERSION", "1.0.0")
    # Nothing may be installed by a check.
    monkeypatch.setattr(cli.subprocess, "run", lambda *args, **kwargs: pytest.fail("the check ran an install"))

    def run(latest=None, *, editable=False, beside_mcp_server=False, version=None):
        if version:
            monkeypatch.setattr(cli, "_VERSION", version)
        if latest:
            httpx_mock.add_response(url=PYPI, json={"info": {"version": latest}})
        monkeypatch.setattr(version_check, "is_editable_install", lambda package: editable)
        monkeypatch.setattr(cli, "installed_in_this_environment", lambda package: beside_mcp_server)
        result = CliRunner().invoke(cli.main, ["update", "--check"])
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    return run


def test_the_check_reports_a_newer_version_and_installs_nothing(check):
    answer = check("1.2.0")
    assert answer == {"status": "update-available", "version": "1.0.0", "latest": "1.2.0",
                      "next_step": "Tell the user a newer version is out, then run 'snaplii update' to install it."}


def test_the_check_says_up_to_date_only_when_pypi_said_so(check):
    assert check("1.0.0") == {"status": "up-to-date", "version": "1.0.0", "latest": "1.0.0"}
    # An older release on PyPI (this version is ahead of it) is not an update.
    assert check("0.9.0")["status"] == "up-to-date"


def test_no_answer_from_pypi_is_not_read_as_up_to_date(check, httpx_mock):
    httpx_mock.add_exception(httpx.ConnectError("no network"), url=PYPI)
    answer = check()
    assert answer["status"] == "check-failed" and answer["version"] == "1.0.0"
    assert "not known whether a newer version is out" in answer["next_step"]
    assert "latest" not in answer


def test_an_error_page_from_pypi_is_a_failed_check(check, httpx_mock):
    httpx_mock.add_response(url=PYPI, status_code=503, text="unavailable")
    assert check()["status"] == "check-failed"


def test_beside_the_mcp_server_the_check_sends_the_agent_to_the_installer(check):
    # The installer builds both into one environment; `snaplii update` would upgrade the CLI only.
    answer = check("1.2.0", beside_mcp_server=True)
    assert answer["status"] == "update-available"
    for needle in ("update both with the installer", "v1.2.0", "scripts/install.py", "--source",
                   "Do not run 'snaplii update' here"):
        assert needle in answer["next_step"], needle


def test_an_editable_install_is_updated_from_its_checkout(check):
    answer = check("1.2.0", editable=True, beside_mcp_server=True)
    assert answer["status"] == "update-available" and "git pull" in answer["next_step"]
    assert "snaplii update" not in answer["next_step"]


def test_a_candidate_is_not_checked_against_pypi(check, httpx_mock):
    answer = check(version="1.1.0rc1")
    assert answer["status"] == "candidate-pinned" and answer["version"] == "1.1.0rc1"
    assert httpx_mock.get_requests() == []


def test_the_check_asks_pypi_every_time_and_keeps_the_answer_for_the_daily_check(check, tmp_path, httpx_mock):
    store = ConfigStore(tmp_path / "config.json")
    # The daily check saw nothing newer a moment ago; the explicit check still asks.
    store.set("_version_check_snaplii_cli", {"latest": "1.0.0", "checked_at": time.time()})
    assert check("1.3.0")["latest"] == "1.3.0"
    assert len(httpx_mock.get_requests()) == 1
    assert ConfigStore(tmp_path / "config.json").get("_version_check_snaplii_cli")["latest"] == "1.3.0"


def test_check_now_never_raises_and_survives_a_store_it_cannot_write(httpx_mock):
    class ReadOnlyStore:
        def set(self, key, value):
            raise OSError("read-only")

    httpx_mock.add_response(url=PYPI, json={"info": {"version": "2.0.0"}})
    assert version_check.check_now(ReadOnlyStore(), current="1.0.0") == {
        "current": "1.0.0", "latest": "2.0.0", "update_available": True}
    httpx_mock.add_response(url=PYPI, json={"unexpected": "shape"})
    assert version_check.check_now(ReadOnlyStore(), current="1.0.0") == {"current": "1.0.0", "error": "KeyError"}


def test_update_without_the_flag_still_installs(tmp_path, monkeypatch, httpx_mock):
    monkeypatch.setenv("SNAPLII_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setattr(cli, "_VERSION", "1.0.0")
    monkeypatch.setattr(version_check, "pkg_version", lambda package: "1.0.0")
    monkeypatch.setattr(version_check, "is_editable_install", lambda package: False)
    httpx_mock.add_response(url=PYPI, json={"info": {"version": "1.2.0"}})
    ran = []

    class Finished:
        returncode, stderr = 0, ""

    monkeypatch.setattr(cli.subprocess, "run", lambda command, **kwargs: ran.append(command) or Finished())
    result = CliRunner().invoke(cli.main, ["update"])
    assert json.loads(result.output) == {"status": "updated", "from": "1.0.0", "to": "1.2.0"}
    assert ran and ran[0][1:] == ["-m", "pip", "install", "-U", "snaplii-cli"]


def test_the_check_needs_no_session_and_works_in_instinct(check, monkeypatch):
    monkeypatch.setenv("INSTINCT_AGENT_ID", "synthetic-value")
    monkeypatch.setattr(cli, "GatewayClient", lambda *args, **kwargs: pytest.fail("no gateway client for a check"))
    assert check("1.0.0")["status"] == "up-to-date"


def test_the_skill_and_the_guide_tell_an_agent_to_check_periodically():
    skill = (ROOT / "skills/snaplii-cli_en.md").read_text()
    assert "**Check for an update periodically.**" in skill
    assert "At the start of a session, and once a day in a long one, run `snaplii update --check`" in skill
    assert "installs nothing" in skill and "update the way its `next_step` says" in skill
    # The built files agents install carry it too.
    assert "`snaplii update --check`" in (ROOT / "clawhub-publish/snaplii-cli_en.md").read_text()
    overview = " ".join(guide.render_guide().split())
    assert "Check for a newer version at the start of a session: snaplii update --check" in overview
    task = " ".join(guide.task_named("update").text.split())
    assert "snaplii update --check" in task and "Nothing is installed by the check" in task
    assert "Check at the start of a session, or once a day in a long one" in task
