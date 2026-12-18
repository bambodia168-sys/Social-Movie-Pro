from episode_detector import episode_number, chinese_number, scan

def test_episode_names():
    assert episode_number("EP01.mp4") == 1
    assert episode_number("Episode_03.mp4") == 3
    assert episode_number("Drama_S01E04.mp4") == 4
    assert episode_number("第05集.mp4") == 5
    assert episode_number("第六集.mp4") == 6
    assert episode_number("ភាគទី០៧.mp4") == 7

def test_chinese_numbers():
    assert chinese_number("十二") == 12
    assert chinese_number("二十三") == 23
    assert chinese_number("一百零五") == 105

def test_scan_sort(tmp_path):
    for name in ("EP10.mp4","EP02.mp4","EP01.mp4","ignored.txt"):
        (tmp_path / name).touch()
    assert [p["episode"] for p in scan(tmp_path)] == [1,2,10]
