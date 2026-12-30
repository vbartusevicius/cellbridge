"""Connections to the small contacts of a battery pack. Every contact must survive the full pack voltage."""

from __future__ import annotations

from parts import clamp_bat54s, res


def sense_contact(contact: str, pin: str, *, series: str, clamp: str) -> None:
    """Logic or ADC input. 42 V on the contact puts 0.8 mA into the clamp, which the supply of the MCU takes up."""
    res(series, "47k", contact, pin)
    clamp_bat54s(clamp, "SGND", "ADAPT_3V3", pin)
