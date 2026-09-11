from auto_invest.config import Settings


def test_defaults_are_paper_safe():
    s = Settings(_env_file=None)
    assert s.broker == "sim"
    assert s.is_live_allowed is False
    assert s.mode_label == "SIM"


def test_live_requires_both_gates():
    assert Settings(_env_file=None, ibkr_live=True, confirm_real_money="").is_live_allowed is False
    assert Settings(_env_file=None, ibkr_live=False, confirm_real_money="I_UNDERSTAND").is_live_allowed is False
    s = Settings(_env_file=None, broker="ibkr", ibkr_live=True, confirm_real_money="I_UNDERSTAND")
    assert s.is_live_allowed is True
    assert s.mode_label == "IBKR LIVE"


def test_ibkr_paper_label():
    assert Settings(_env_file=None, broker="ibkr").mode_label == "IBKR PAPER"
