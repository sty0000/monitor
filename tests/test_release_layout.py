from monitor.release_layout import ReleaseLayout, ReleaseSwitcher


def test_release_switcher_dry_run_and_explicit_switch(tmp_path) -> None:
    layout = ReleaseLayout(tmp_path)
    switcher = ReleaseSwitcher(layout)
    assert switcher.switch("0.2", dry_run=True) == tmp_path / "releases" / "0.2"
    assert switcher.current() is None

    release = layout.release_path("0.2")
    release.mkdir(parents=True)
    switcher.switch("0.2", dry_run=False)
    assert switcher.current() == "0.2"
