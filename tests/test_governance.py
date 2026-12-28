import re

import duckdb
import pytest
from kb import ROOT

SCRIPT = (ROOT / "snowflake" / "setup" / "07_governance.sql").read_text(encoding="utf-8")


def body(policy):
    return re.search(rf"policy ANALYTICS\.GOVERNANCE\.{policy} as .*? ->(.*?);", SCRIPT, re.S)[1]


def as_role(role, sql):
    db = duckdb.connect()
    db.execute("attach ':memory:' as ANALYTICS")
    db.execute("create schema ANALYTICS.GOVERNANCE")
    db.execute("create table ANALYTICS.GOVERNANCE.KITCHEN_ACCESS (role_name varchar, kitchen_id varchar)")
    db.execute("insert into ANALYTICS.GOVERNANCE.KITCHEN_ACCESS values ('PLATFORM_KITCHEN_PARTNER', 'K03')")
    return [row[0] for row in db.execute(sql.replace("current_role()", f"'{role}'")).fetchall()]


@pytest.mark.parametrize("role, phone", [
    ("PLATFORM_PII_READER", "0012345678"),
    ("PLATFORM_TRANSFORMER", "0012345678"),
    ("PLATFORM_CI", "0012345678"),
    ("PLATFORM_ANALYST", "*******678"),
    ("PLATFORM_KITCHEN_PARTNER", "*******678"),
    ("SYSADMIN", "*******678"),
])
def test_only_the_phone_reader_and_the_two_build_roles_read_the_phone(role, phone):
    assert as_role(role, f"select {body('MASK_PHONE')} from (values ('0012345678')) as orders (val)") == [phone]


def test_a_masked_phone_stays_the_same_when_a_view_masks_it_again():
    assert as_role("PLATFORM_ANALYST", f"select {body('MASK_PHONE')} from (values ('*******678'), (null)) as orders (val)") == ["*******678", None]


@pytest.mark.parametrize("role, kitchens", [
    ("PLATFORM_TRANSFORMER", ["K01", "K03", "all"]),
    ("PLATFORM_ANALYST", ["K01", "K03", "all"]),
    ("PLATFORM_PII_READER", ["K01", "K03", "all"]),
    ("PLATFORM_CI", ["K01", "K03", "all"]),
    ("PLATFORM_KITCHEN_PARTNER", ["K03"]),
    ("SYSADMIN", []),
])
def test_a_partner_reads_its_kitchen_and_not_the_total_row(role, kitchens):
    assert as_role(role, f"select kitchen_id from (values ('K01'), ('K03'), ('all')) as cube (kitchen_id) where {body('KITCHEN_ROWS')}") == kitchens


def test_the_policies_take_and_return_the_types_of_their_columns():
    assert "MASK_PHONE as (val varchar) returns varchar ->" in SCRIPT
    assert "KITCHEN_ROWS as (kitchen_id varchar) returns boolean ->" in SCRIPT
