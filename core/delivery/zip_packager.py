"""zip 交付打包器：写出 manifest.json，并把产物、证据与清单打进 delivery.zip。"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime

from core.contracts import ContractRegistry, parse_ref
from core.hashing import sha256_file

from .interfaces import DeliveryError, PackageRequest, PackageResult

MANIFEST_CONTRACT = "manifest@1.0.0"


def _zip_timestamp(created_at: str) -> tuple[int, int, int, int, int, int]:
    moment = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ")
    return (moment.year, moment.month, moment.day, moment.hour, moment.minute, moment.second)


class ZipPackager:
    package_name = "delivery.zip"

    def __init__(self, registry: ContractRegistry) -> None:
        self._registry = registry

    def package(self, request: PackageRequest) -> PackageResult:
        items = []
        for item in request.items:
            if sha256_file(item.path) != item.sha256:
                raise DeliveryError(f"产物 {item.name} 与证据记录的摘要不符，拒绝打包")
            items.append(
                {
                    "path": item.name,
                    "role": item.role,
                    "media_type": item.media_type,
                    "sha256": item.sha256,
                    "bytes": item.bytes,
                }
            )
        manifest = {
            "contract": MANIFEST_CONTRACT,
            "run_id": request.run_id,
            "created_at": request.created_at,
            "vertical": dict(request.vertical),
            "verdict": request.verdict,
            "evidence": {
                "path": request.evidence_name,
                "sha256": request.evidence_sha256,
                "bytes": request.evidence_bytes,
            },
            "items": items,
            "package": self.package_name,
        }
        issues = self._registry.validate(parse_ref(MANIFEST_CONTRACT), manifest)
        if issues:
            raise DeliveryError("交付清单不符合契约：" + "；".join(str(issue) for issue in issues))

        manifest_path = request.out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        package_path = request.out_dir / self.package_name
        timestamp = _zip_timestamp(request.created_at)
        entries = [(item.name, item.path) for item in request.items]
        entries.append((request.evidence_name, request.out_dir / request.evidence_name))
        entries.append(("manifest.json", manifest_path))
        with zipfile.ZipFile(package_path, "w") as archive:
            for name, path in entries:
                info = zipfile.ZipInfo(name, date_time=timestamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, path.read_bytes())
        return PackageResult(manifest_path=manifest_path, package_path=package_path, manifest=manifest)
