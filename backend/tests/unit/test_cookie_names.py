from jobradar.interfaces.api.app import cookie_names


def test_default_port_keeps_the_plain_names() -> None:
    assert cookie_names(False, 8765) == ("jr_session", "jr_csrf")


def test_a_second_instance_on_another_port_gets_its_own_cookies() -> None:
    # Browsers share cookies across ports, so 8766 must not overwrite 8765's sign-in.
    assert cookie_names(False, 8766) == ("jr_session_8766", "jr_csrf_8766")


def test_saas_uses_host_prefixed_names_on_any_port() -> None:
    assert cookie_names(True, 8443) == ("__Host-jr_session", "__Host-jr_csrf")
