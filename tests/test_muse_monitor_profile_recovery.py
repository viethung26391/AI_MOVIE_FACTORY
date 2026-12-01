"""Existing Chrome profile location only; no browser, cookies or provider I/O."""
import pytest
from app import login_manager as m,d_storage as d,workspace_paths as w

PID='MPL_543857979086'

@pytest.fixture
def homes(tmp_path,monkeypatch):
    active=tmp_path/'LIVE_FILM'
    original=tmp_path/'ORIGINAL'
    active.mkdir();original.mkdir()
    policy={'active_home':str(active),'muse_home':str(original)}
    monkeypatch.setattr(d,'read_policy',lambda root:policy)
    monkeypatch.setattr(w,'read_layout',lambda root:{'muse_home':str(original)})
    return active,original

def profile(home,pid=PID):
    p=home/'muse_login_profiles'/pid
    p.mkdir(parents=True)
    return p

def test_recovered_slot_uses_original_folder_in_place(homes):
    active,original=homes
    old=profile(original)
    assert m.monitor_profile_dir(active,PID)==old
    assert not (active/'muse_login_profiles').exists()

def test_existing_active_profile_preserved(homes):
    active,original=homes
    new=profile(active);profile(original)
    assert m.monitor_profile_dir(active,PID)==new

def test_missing_profile_no_creation(homes):
    active,original=homes
    profile(original,'MPL_000000000000')
    with pytest.raises(m.LoginError,match='Không tìm thấy'):
        m.monitor_profile_dir(active,PID)
    assert not (active/'muse_login_profiles').exists()

def test_unknown_policy_disallows_legacy(homes,monkeypatch):
    active,original=homes
    profile(original)
    monkeypatch.setattr(d,'read_policy',lambda root:None)
    with pytest.raises(m.LoginError):m.monitor_profile_dir(active,PID)

def test_mismatched_layout_disallows_legacy(homes,monkeypatch):
    active,original=homes
    profile(original)
    monkeypatch.setattr(w,'read_layout',lambda root:{'muse_home':str(active)})
    with pytest.raises(m.LoginError):m.monitor_profile_dir(active,PID)

def test_unrelated_home_disallows_legacy(homes,tmp_path):
    active,original=homes
    profile(original)
    other=tmp_path/'other';other.mkdir()
    with pytest.raises(m.LoginError):m.monitor_profile_dir(other,PID)

def test_invalid_id_and_non_directory_rejected(homes):
    active,original=homes
    with pytest.raises(m.LoginError):m.monitor_profile_dir(active,'../outside')
    p=original/'muse_login_profiles'/PID
    p.parent.mkdir()
    p.write_text('not a profile')
    with pytest.raises(m.LoginError):m.monitor_profile_dir(active,PID)

def test_linked_profile_rejected(homes):
    active,original=homes
    old=profile(original)
    root=active/'muse_login_profiles';root.mkdir()
    import os
    link=root/PID
    if os.name=='nt':w.make_junction(link,old)
    else:link.symlink_to(old,target_is_directory=True)
    with pytest.raises(m.LoginError):m.monitor_profile_dir(active,PID)
