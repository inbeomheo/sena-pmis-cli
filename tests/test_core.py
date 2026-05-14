from pathlib import Path

import pytest

from sena_pmis.config import load_env_file, get_site_profile
from sena_pmis.parser import extract_hidden_fields, parse_inout_events, parse_worker_items
from sena_pmis.rsa import rsa_encrypt_hex


def test_load_env_file_preserves_exclamation_password(tmp_path: Path):
    env = tmp_path / "sena_pmis.env"
    env.write_text("SENA_PMIS_P4_GREEN_ID=demo_user\nSENA_PMIS_P4_GREEN_PASSWORD=demo-password!\n", encoding="utf-8")

    data = load_env_file(env)

    assert data["SENA_PMIS_P4_GREEN_ID"] == "demo_user"
    assert data["SENA_PMIS_P4_GREEN_PASSWORD"] == "demo-password!"


def test_get_site_profile_maps_green_and_cho_projects(tmp_path: Path):
    env = tmp_path / "sena_pmis.env"
    env.write_text(
        "SENA_PMIS_P4_GREEN_ID=green_user\n"
        "SENA_PMIS_P4_GREEN_PASSWORD=green-secret\n"
        "SENA_PMIS_P4_CHO_ID=cho_user\n"
        "SENA_PMIS_P4_CHO_PASSWORD=cho-secret\n",
        encoding="utf-8",
    )

    green = get_site_profile("green", env)
    cho = get_site_profile("cho", env)

    assert green.username == "green_user"
    assert green.project == "SECLP00001"
    assert green.label == "P4 그린동 PH.4"
    assert cho.username == "cho_user"
    assert cho.project == "SECLP00002"
    assert cho.label == "P4 초순수 PH.4"


def test_extract_hidden_fields_from_login_page():
    html = '''<form><input type="hidden" name="__VIEWSTATE" value="vs" />
    <input type="hidden" id="RSAModulus" value="ABCD" />
    <input type="hidden" id="RSAExponent" value="010001" /></form>'''

    fields = extract_hidden_fields(html)

    assert fields["__VIEWSTATE"] == "vs"
    assert fields["RSAModulus"] == "ABCD"
    assert fields["RSAExponent"] == "010001"


def test_rsa_encrypt_hex_uses_pkcs1_v15_shape():
    modulus = "C616F02696D7C80B31058122151C038385E8289303629B301BFD44A1543F4C21F225AA6E9B989E341992B9724BF634CBC1EF2B258C4CBC5A0DD75792E3C6D1225153AA37E13B04AF55FEA84CAF0C785AFD6DAC02E6156DA63B58B53B3A557E6EF618D6BA154F8A473B6FEDD18309D13552DA60A7DF4BC0067670E68B5B1F8309"
    exponent = "010001"

    cipher = rsa_encrypt_hex("demo_user", modulus, exponent, randbytes=lambda n: b"\x01" * n)

    assert len(cipher) == len(modulus)
    assert int(cipher, 16) > 0


def test_parse_worker_items_extracts_encoded_popup_args_and_metadata():
    html = '''<table><tr>
      <td>1</td><td>한성크린텍</td><td>관리자</td><td>홍*동</td><td>x</td><td>900101</td><td>배관</td><td>반장</td>
      <td><a onclick="popupTimebook('abc%2F%3D','chk%2B%3D','S')">보기</a></td>
    </tr></table>'''

    items = parse_worker_items(html)

    assert len(items) == 1
    assert items[0].mpw_idx == "abc%2F%3D"
    assert items[0].mpw_chk_idx == "chk%2B%3D"
    assert items[0].company == "한성크린텍"
    assert items[0].masked_name == "홍*동"


def test_parse_inout_events_keeps_rows_for_target_date_only():
    html = '''<table>
      <tr><td>홍길동</td><td>2026-05-14 07:01</td><td>IN</td><td>I</td><td>2026-05-14 07:01:03</td></tr>
      <tr><td>홍길동</td><td>2026-05-14 17:31</td><td>OUT</td><td>O</td><td>2026-05-14 17:31:59</td></tr>
      <tr><td>홍길동</td><td>2026-05-13 17:31</td><td>OUT</td><td>O</td><td>2026-05-13 17:31:59</td></tr>
    </table>'''

    events = parse_inout_events(html, "2026-05-14")

    assert [e.kind for e in events] == ["IN", "OUT"]
    assert events[0].name == "홍길동"
    assert events[0].time == "07:01:03"
