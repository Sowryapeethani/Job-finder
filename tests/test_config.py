from pathlib import Path

import pytest

from scout.config import ConfigError, PreferencesNotFilled, load_config

ALL_ANY = ("preferences: {locations: any, remote_ok: true, min_salary: any, "
           "max_yoe: any, job_types: any}\n")


def test_load_config_minimal(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies:\n  - {name: Acme, source: greenhouse, slug: acme}\n" + ALL_ANY)
    s = load_config(p)
    assert s.companies[0].slug == "acme" and s.scoring.top_n == "all"


def test_any_means_no_restriction(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: []\n" + ALL_ANY)
    prefs = load_config(p).preferences
    assert prefs.job_types == "any" and prefs.max_yoe == "any"


def test_unfilled_preferences_listed(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: []\npreferences: {locations: [], remote_ok: true, max_yoe: , job_types: any}\n")
    with pytest.raises(PreferencesNotFilled) as e:
        load_config(p)
    assert e.value.fields == ["locations", "min_salary", "max_yoe"]
    assert "write 'any'" in str(e.value)


def test_false_and_zero_count_as_filled(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: []\npreferences: {locations: any, remote_ok: false, "
                 "min_salary: any, max_yoe: 0, job_types: any}\n")
    prefs = load_config(p).preferences
    assert prefs.remote_ok is False and prefs.max_yoe == 0


def test_load_config_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="nope.yaml"):
        load_config(tmp_path / "nope.yaml")


def test_load_config_bad_job_type(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: []\npreferences: {locations: any, remote_ok: true, min_salary: any, "
                 "max_yoe: any, job_types: [weekend]}\n")
    with pytest.raises(ConfigError):
        load_config(p)


def test_repo_config_yaml_has_valid_company_list():
    # Only the companies part: the preferences in config.yaml are my own and change.
    import yaml

    companies = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))["companies"]
    assert companies and all({"name", "source", "slug"} <= set(c) for c in companies)


# ---- review fixes -------------------------------------------------------------------------

def test_any_is_case_insensitive(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: []\npreferences: {locations: Any, remote_ok: true, min_salary: ANY, "
                 "max_yoe: any, job_types: Any}\n")
    prefs = load_config(p).preferences
    assert prefs.locations == "any" and prefs.min_salary == "any" and prefs.job_types == "any"


def test_bad_value_gives_config_error_naming_field(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: []\npreferences: {locations: any, remote_ok: true, min_salary: any, "
                 "max_yoe: any, job_types: full_time}\n")
    with pytest.raises(ConfigError, match="job_types"):
        load_config(p)


def test_yaml_syntax_error_gives_config_error(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("companies: [\n")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(p)


def test_countries_optional_and_case_insensitive(tmp_path):
    base = "companies: []\npreferences: {locations: any, remote_ok: true, min_salary: any, max_yoe: any, job_types: any%s}\n"
    p = tmp_path / "c.yaml"
    p.write_text(base % "")
    assert load_config(p).preferences.countries == "any"
    p.write_text(base % ", countries: ANY")
    assert load_config(p).preferences.countries == "any"
    p.write_text(base % ", countries: [India, USA]")
    assert load_config(p).preferences.countries == ["India", "USA"]
    p.write_text(base % ", countries: ")
    assert load_config(p).preferences.countries == "any"


def test_levels_optional(tmp_path):
    base = "companies: []\npreferences: {locations: any, remote_ok: true, min_salary: any, max_yoe: any, job_types: any%s}\n"
    p = tmp_path / "c.yaml"
    p.write_text(base % "")
    assert load_config(p).preferences.levels == "any"
    p.write_text(base % ", levels: [entry, mid]")
    assert [lv.value for lv in load_config(p).preferences.levels] == ["entry", "mid"]


# ---- posted_within and top_n ---------------------------------------------------------------

from datetime import timedelta

from scout.config import window_to_timedelta


@pytest.mark.parametrize("text,expected", [
    ("any", None), ("ANY", None), ("24h", timedelta(hours=24)), ("24hrs", timedelta(hours=24)),
    ("day", timedelta(days=1)), ("3d", timedelta(days=3)), ("week", timedelta(days=7)),
    ("2 weeks", timedelta(days=14)), ("month", timedelta(days=30)),
    ("3months", timedelta(days=90)), ("year", timedelta(days=365)),
])
def test_window_to_timedelta(text, expected):
    assert window_to_timedelta(text) == expected


def test_window_rejects_nonsense():
    with pytest.raises(ValueError, match="posted_within"):
        window_to_timedelta("fortnightish")


def test_posted_within_and_top_n_in_config(tmp_path):
    base = ("companies: []\npreferences: {locations: any, remote_ok: true, min_salary: any, "
            "max_yoe: any, job_types: any%s}\n%s")
    p = tmp_path / "c.yaml"
    p.write_text(base % ("", ""))
    s = load_config(p)
    assert s.preferences.posted_within == "any" and s.scoring.top_n == "all"
    p.write_text(base % (", posted_within: week", "scoring: {top_n: 5}\n"))
    s = load_config(p)
    assert s.preferences.posted_within == "week" and s.scoring.top_n == 5
    p.write_text(base % (", posted_within: whenever", ""))
    with pytest.raises(ConfigError, match="posted_within"):
        load_config(p)
