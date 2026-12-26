import pytest

from openf1.services.f1_scraping.session_result import _parse_page


@pytest.mark.parametrize("time_column", ["Q1", "TIME / RETIRED"])
def test_session_result_positions_are_integers_or_null(tmp_path, time_column):
    page = tmp_path / "results.html"
    page.write_text(
        f"""
        <table class="Table-module_table__cKsW2">
          <thead><tr><th>Pos.</th><th>No.</th><th>{time_column}</th><th>Laps</th></tr></thead>
          <tbody>
            <tr><td>21</td><td>77</td><td>1:35.984</td><td>10</td></tr>
            <tr><td>RT</td><td>6</td><td></td><td>3</td></tr>
            <tr><td></td><td>10</td><td>DSQ</td><td>2</td></tr>
            <tr><td>NC</td><td>14</td><td>DNF</td><td>1</td></tr>
            <tr><td></td><td>18</td><td>DNS</td><td>0</td></tr>
          </tbody>
        </table>
        """,
        encoding="utf-8",
    )

    results = _parse_page(page)
    assert [row["position"] for row in results] == [21, None, None, None, None]
    assert results[1]["driver_number"] == 6
    assert results[1]["number_of_laps"] == 3
    assert not results[1]["dsq"]
    assert results[2]["dsq"]
    assert results[3]["dnf"]
    assert results[4]["dns"]


def test_qualifying_dq_in_position_preserves_times(tmp_path):
    page = tmp_path / "qualifying.html"
    page.write_text(
        """
        <table class="Table-module_table__cKsW2">
          <thead><tr><th>Pos.</th><th>No.</th><th>Q1</th><th>Q2</th><th>Q3</th></tr></thead>
          <tbody>
            <tr><td>1</td><td>12</td><td>1:28.653</td><td>1:28.289</td><td>1:27.798</td></tr>
            <tr><td>DQ</td><td>6</td><td></td><td>1:28.941</td><td>1:28.789</td></tr>
          </tbody>
        </table>
        """,
        encoding="utf-8",
    )

    leader, disqualified = _parse_page(page)
    assert not leader["dsq"]
    assert disqualified["dsq"]
    assert disqualified["position"] is None
    assert disqualified["duration"] == [None, 88.941, 88.789]
    assert disqualified["gap_to_leader"] == [None, 0.652, 0.991]
