from app.main import AuthzRequest, Ref, decide


def user(email, role="USER"):
    return Ref(type="User", id=email, attrs={"role": role})


def journey(owner):
    return Ref(type="Journey", id="j1", attrs={"owner": {"type": "User", "id": owner}})


def endpoint(read_only, area):
    return Ref(type="Endpoint", id="e1", attrs={"readOnly": read_only, "area": area})


AGENT = Ref(type="Service", id="agent")


def check(principal, action, resource):
    return decide(AuthzRequest(principal=principal, action=action, resource=resource))


def test_owner_may_view_save_and_delete_own_journey():
    for action in ("viewJourney", "saveJourney", "deleteJourney"):
        assert check(user("a@x.com"), action, journey("a@x.com"))


def test_other_user_may_not_touch_the_journey():
    for action in ("viewJourney", "saveJourney", "deleteJourney"):
        assert not check(user("b@x.com"), action, journey("a@x.com"))


def test_admin_role_does_not_grant_access_to_other_users_journeys():
    assert not check(user("boss@x.com", "ADMIN"), "viewJourney", journey("a@x.com"))


def test_only_admins_open_the_admin_area():
    area = Ref(type="AdminArea", id="main")
    assert check(user("boss@x.com", "ADMIN"), "viewAdmin", area)
    assert not check(user("a@x.com", "USER"), "viewAdmin", area)


def test_agent_may_call_read_only_timetable_and_assessment_endpoints():
    assert check(AGENT, "callInternal", endpoint(True, "timetable"))
    assert check(AGENT, "callInternal", endpoint(True, "assessment"))


def test_agent_may_not_call_endpoints_that_change_things():
    assert not check(AGENT, "callInternal", endpoint(False, "timetable"))
    assert not check(AGENT, "callInternal", endpoint(False, "admin"))


def test_agent_may_not_call_other_areas_even_if_read_only():
    assert not check(AGENT, "callInternal", endpoint(True, "admin"))


def test_unknown_service_gets_nothing():
    other = Ref(type="Service", id="collector")
    assert not check(other, "callInternal", endpoint(True, "timetable"))