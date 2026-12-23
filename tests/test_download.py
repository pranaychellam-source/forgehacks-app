from src.download import checksum, outage_files


def test_only_the_yearly_outage_files():
    f = lambda n: {"name": n, "computed_md5": "m", "download_url": "u"}
    listing = {"files": [f("eaglei_outages_2023.csv"), f("MCC.csv"), f("eaglei_outages_2022.csv")]}
    assert [x[0] for x in outage_files(listing)] == ["eaglei_outages_2022.csv", "eaglei_outages_2023.csv"]


def test_checksum(tmp_path):
    (tmp_path / "a").write_bytes(b"hello")
    assert checksum(tmp_path / "a") == "5d41402abc4b2a76b9719d911017c592"
