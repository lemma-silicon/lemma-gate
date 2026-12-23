import pytest

from lemma_gate.config import ConfigError, load


def test_valid_config(project):
    config = load(project())
    assert config.top == "slot"
    assert config.reset.active == "low"
    assert config.formal.depth == 6
    assert config.name(config.rtl[0]) == "slot.sv"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"typo": 1}, "unknown setting"),
        ({"formal": {"dept": 3}}, "unknown setting"),
        ({"formal": {"depth": 0}}, "at least 1"),
        ({"formal": {"depth": "9"}}, "invalid value"),
        ({"formal": {"bmc_engine": "smtbmc z3\n[script]"}}, "invalid value"),
        ({"mutation": {"held_out_fraction": 1.0}}, "between 0 and 1"),
        ({"mutation": {"tuning_threshold": 1.5}}, "from 0 to 1"),
        ({"rtl": []}, "at least one file"),
        ({"rtl": ["none.sv"]}, "no such file"),
        ({"top": "a b"}, "identifier"),
        ({"reset": {"signal": "rst_n", "active": "lo"}}, "low or high"),
        ({"version": 2}, "must be 1"),
    ],
)
def test_bad_settings_are_errors(project, change, message):
    with pytest.raises(ConfigError, match=message):
        load(project(**change))


def test_names_do_not_depend_on_where_the_project_is(project, tmp_path):
    path = project()
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "pkg.sv").write_text("package pkg; endpackage\n")
    config = load(project(rtl=["../shared/pkg.sv", "slot.sv"]))
    assert [config.name(p) for p in config.rtl] == ["shared/pkg.sv", "project/slot.sv"]
    assert config.path == path.resolve()
