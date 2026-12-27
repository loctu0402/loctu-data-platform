from types import SimpleNamespace

import pytest
from jinja2 import Environment
from kb import ROOT

MACRO = (ROOT / "dbt" / "macros" / "hash_key.sql").read_text(encoding="utf-8")


def stop(message):
    raise RuntimeError(message)


def render(target, environment, execute=True):
    return Environment().from_string(MACRO + "{{ hash_key('user_id') }}").render(
        env_var=environment.get,
        target=SimpleNamespace(name=target),
        execute=execute,
        exceptions=SimpleNamespace(raise_compiler_error=stop),
    ).strip()


@pytest.mark.parametrize("target", ["dev", "prod"])
def test_a_salt_that_is_set_goes_into_the_hash(target):
    assert render(target, {"DBT_HASH_SALT": "pepper"}) == "sha2(user_id || 'pepper')"


@pytest.mark.parametrize("environment", [{}, {"DBT_HASH_SALT": ""}])
def test_without_a_salt_dev_uses_the_development_salt(environment):
    assert render("dev", environment) == "sha2(user_id || 'dev-salt')"


@pytest.mark.parametrize("target", ["prod", "staging"])
@pytest.mark.parametrize("environment", [{}, {"DBT_HASH_SALT": ""}])
def test_without_a_salt_the_builds_people_read_stop_when_dbt_executes_and_not_when_it_parses(environment, target):
    render(target, environment, execute=False)
    with pytest.raises(RuntimeError, match=f"DBT_HASH_SALT: {target}"):
        render(target, environment)
