import pytest
from pydantic import TypeAdapter, ValidationError

from app import engine, transforms
from app.catalog import SOURCE_FIELDS
from app.schemas import FieldMapping, PlanContent
from app.transforms import Transformation, TransformError

T = TypeAdapter(Transformation)


def run(spec, value):
    return transforms.apply(T.validate_python(spec), value)


@pytest.mark.parametrize("spec,value,expected", [
    ({"type": "direct_copy"}, " a ", " a "),
    ({"type": "string_to_integer"}, "0042", 42),
    ({"type": "string_to_integer"}, "-7", -7),
    ({"type": "integer_to_string"}, 501, "501"),
    ({"type": "split_full_name", "part": "first"}, "Ana Maria Costa", "Ana"),
    ({"type": "split_full_name", "part": "last"}, "Ana Maria Costa", "Maria Costa"),
    ({"type": "split_full_name", "part": "last"}, "Madonna", None),
    ({"type": "trim_whitespace"}, "  a b ", "a b"),
    ({"type": "uppercase"}, "us", "US"),
    ({"type": "lowercase"}, "ACTIVE", "active"),
    ({"type": "default_value", "value": 0}, "  ", 0),
    ({"type": "default_value", "value": 0}, "5", "5"),
    ({"type": "date_format", "input_format": "MM/DD/YYYY"}, "02/29/2020", "2020-02-29"),
    ({"type": "date_format", "input_format": "YYYYMMDD", "output_format": "DD-MM-YYYY"}, "20210304", "04-03-2021"),
    ({"type": "uppercase"}, None, None),
])
def test_supported_transformations(spec, value, expected):
    assert run(spec, value) == expected


@pytest.mark.parametrize("spec,value", [
    ({"type": "string_to_integer"}, "12.5"),
    ({"type": "string_to_integer"}, "1,250"),
    ({"type": "string_to_integer"}, "9" * 19),
    ({"type": "string_to_integer"}, "٣"),
    ({"type": "integer_to_string"}, "x"),
    ({"type": "date_format", "input_format": "MM/DD/YYYY"}, "02/30/2020"),
    ({"type": "date_format", "input_format": "MM/DD/YYYY"}, "2/3/2020"),
])
def test_bad_values_raise(spec, value):
    with pytest.raises(TransformError):
        run(spec, value)


@pytest.mark.parametrize("spec", [
    {"type": "python", "code": "import os"}, {"type": "sql"}, {"type": "uppercase", "code": "x"},
    {"type": "split_full_name", "part": "middle"}, {"type": "date_format", "input_format": "%Y"},
])
def test_unsupported_transformations_cannot_be_constructed(spec):
    with pytest.raises(ValidationError):
        T.validate_python(spec)


GOOD = {"cust_id": "7", "full_name": " Ana Costa ", "email_addr": "Ana@Example.com", "phone_no": None, "age": "30",
        "signup_dt": "01/31/2020", "country_cd": "br", "zip": 501, "acct_status": "Active", "loyalty_pts": "",
        "notes": None}


def plan():
    trim = {"type": "trim_whitespace"}

    def m(target, source, *chain):
        return FieldMapping(target_field=target, source_field=source, transformations=list(chain))
    return PlanContent(mappings=[
        m("customer_id", "cust_id", {"type": "string_to_integer"}),
        m("first_name", "full_name", trim, {"type": "split_full_name", "part": "first"}),
        m("last_name", "full_name", trim, {"type": "split_full_name", "part": "last"}),
        m("email", "email_addr", trim, {"type": "lowercase"}),
        m("age", "age", {"type": "string_to_integer"}),
        m("signup_date", "signup_dt", {"type": "date_format", "input_format": "MM/DD/YYYY"}),
        m("country_code", "country_cd", {"type": "uppercase"}),
        m("postal_code", "zip", {"type": "integer_to_string"}),
        m("status", "acct_status", {"type": "lowercase"}),
        m("customer_segment", None, {"type": "default_value", "value": "standard"}),
    ])


def rows(*overrides):
    return [{**GOOD, "source_record_id": f"R{i}", **o} for i, o in enumerate(overrides)]


def test_valid_record_is_transformed():
    [r] = engine.transform_and_validate(rows({}), plan(), [])
    assert r.accepted
    assert r.target == {"customer_id": 7, "first_name": "Ana", "last_name": "Costa", "email": "ana@example.com",
                        "phone": None, "age": 30, "signup_date": "2020-01-31", "country_code": "BR",
                        "postal_code": "501", "status": "active", "loyalty_points": None,
                        "customer_segment": "standard"}


@pytest.mark.parametrize("override,field,code", [
    ({"email_addr": " "}, "email", "missing_required"),
    ({"full_name": "Madonna"}, "last_name", "missing_required"),
    ({"age": "forty"}, "age", "invalid_type"),
    ({"signup_dt": "2020-13-01"}, "signup_date", "invalid_type"),
    ({"age": "212"}, "age", "constraint_violation"),
    ({"acct_status": "Gone"}, "status", "constraint_violation"),
    ({"email_addr": "nope"}, "email", "constraint_violation"),
])
def test_rejection_keeps_field_level_evidence(override, field, code):
    [r] = engine.transform_and_validate(rows(override), plan(), [])
    [e] = r.errors
    assert (e["target_field"], e["code"]) == (field, code)
    assert e["source_value"] == next(iter(override.values()))
    assert e["message"]


def test_duplicate_rules():
    other = {"cust_id": "8", "email_addr": "b@x.com"}
    results = engine.transform_and_validate(rows(
        {"age": "bad"},
        {},
        {"email_addr": "c@x.com"},
        {"cust_id": "9", "email_addr": "ANA@example.com"},
        other,
    ), plan(), [{"customer_id": 8, "email": "zzz@x.com"}])
    assert [r.accepted for r in results] == [False, True, False, False, False]
    assert [r.is_duplicate for r in results] == [False, False, True, True, True]
    assert results[2].errors[0]["code"] == results[3].errors[0]["code"] == "duplicate_in_source"
    assert results[4].errors[0]["code"] == "duplicate_in_target"


def codes(p):
    return {(i["code"], i["target_field"]) for i in engine.blocking(engine.check_mappings(p.mappings, SOURCE_FIELDS))}


def test_plan_check_finds_incompatible_types_and_missing_required():
    p = plan()
    assert codes(p) == set()
    p.mappings[0].transformations = [T.validate_python({"type": "direct_copy"})]
    p.mappings = [m for m in p.mappings if m.target_field != "email"]
    assert codes(p) == {("incompatible_type", "customer_id"), ("missing_required_mapping", "email")}
