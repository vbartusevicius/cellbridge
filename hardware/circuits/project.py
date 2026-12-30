"""What only this project knows (see boardkit.project)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

VENDOR_PARTS = Path(__file__).resolve().parents[1] / "product/vendor_connectors_bom.yaml"
ON_THE_BOARDS = {"universal_base_dock"}

PASSIVES = {
    ("C", "1.5nF 100V", "0805"): ("C376932", "CCTC", "TCC0805X7R152K101DT"),
    ("C", "10nF", "0805"): ("C1710", "Samsung", "CL21B103KBANNNC"),
    ("C", "22nF", "0805"): ("C1729", "Samsung", "CL21B223KBANNNC"),
    ("C", "100nF", "0805"): ("C1711", "Samsung", "CL21B104KBCNNNC"),
    ("C", "1uF", "0805"): ("C28323", "Samsung", "CL21B105KBFNNNE"),
    ("C", "10uF", "0805"): ("C15850", "Samsung", "CL21A106KAYNNNE"),
    ("C", "4.7uF 100V", "1206"): ("C237304", "Murata", "GRM31CC72A475KE11L"),
    ("C", "10uF 50V", "1206"): ("C13585", "Samsung", "CL31A106KBHNNNE"),
    ("C", "22uF", "1206"): ("C12891", "Samsung", "CL31A226KAHNNNE"),
    ("R", "22R", "0805"): ("C17561", "UNI-ROYAL", "0805W8F220JT5E"),
    ("R", "0R", "0805"): ("C17477", "UNI-ROYAL", "0805W8F0000T5E"),
    ("R", "100R", "0805"): ("C17408", "UNI-ROYAL", "0805W8F1000T5E"),
    ("R", "330R", "0805"): ("C17630", "UNI-ROYAL", "0805W8F3300T5E"),
    ("R", "470R", "0805"): ("C17710", "UNI-ROYAL", "0805W8F4700T5E"),
    ("R", "1k", "0805"): ("C17513", "UNI-ROYAL", "0805W8F1001T5E"),
    ("R", "1.02k", "0805"): ("C17369", "UNI-ROYAL", "0805W8F1021T5E"),
    ("R", "1.2k", "0805"): ("C17379", "UNI-ROYAL", "0805W8F1201T5E"),
    ("R", "2k", "0805"): ("C17604", "UNI-ROYAL", "0805W8F2001T5E"),
    ("R", "2.2k", "0805"): ("C17520", "UNI-ROYAL", "0805W8F2201T5E"),
    ("R", "4.7k", "0805"): ("C17673", "UNI-ROYAL", "0805W8F4701T5E"),
    ("R", "5.1k", "0805"): ("C27834", "UNI-ROYAL", "0805W8F5101T5E"),
    ("R", "6.8k", "0805"): ("C17772", "UNI-ROYAL", "0805W8F6801T5E"),
    ("R", "10k", "0805"): ("C17414", "UNI-ROYAL", "0805W8F1002T5E"),
    ("R", "22k", "0805"): ("C17560", "UNI-ROYAL", "0805W8F2202T5E"),
    ("R", "27k", "0805"): ("C17593", "UNI-ROYAL", "0805W8F2702T5E"),
    ("R", "30k", "0805"): ("C17621", "UNI-ROYAL", "0805W8F3002T5E"),
    ("R", "49.9k", "0805"): ("C17719", "UNI-ROYAL", "0805W8F4992T5E"),
    ("R", "56k", "0805"): ("C17756", "UNI-ROYAL", "0805W8F5602T5E"),
    ("R", "62k", "0805"): ("C17783", "UNI-ROYAL", "0805W8F6202T5E"),
    ("R", "100k", "0805"): ("C149504", "UNI-ROYAL", "0805W8F1003T5E"),
    ("R", "150k", "0805"): ("C17470", "UNI-ROYAL", "0805W8F1503T5E"),
    ("R", "200k", "0805"): ("C17539", "UNI-ROYAL", "0805W8F2003T5E"),
    ("R", "100k", "1206"): ("C17900", "UNI-ROYAL", "1206W4F1003T5E"),
    ("R", "10m", "2512"): ("C5375464", "Milliohm", "HoYLR2512-3W-10mR-1%"),
    ("R", "300R 2W SR", "2512"): ("C20167104", "YAGEO", "SR2512JK-7W300RL"),
    ("R", "1.5k 2W", "2512"): ("C175461", "", "CRH2512J1K50E04Z"),
}


def assembly_parts(_variant: str, _spec: Mapping[str, Any], _parts: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Battery terminal blocks, case hardware and modules: everything that no board's own parts list holds."""
    vendor_parts = yaml.safe_load(VENDOR_PARTS.read_text(encoding="utf-8"))["vendor_connectors"]
    return [
        {
            "item": part["brand"],
            "qty": 1,
            "part": part["oem_mpn"],
            "description": part["part_role"],
            "source": "; ".join(part["order_from"]),
        }
        for part in vendor_parts
        if part["adapter_id"] not in ON_THE_BOARDS
    ]
