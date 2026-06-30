"""SOC 2 Type II evidence pack — maps audit events to Trust Service Criteria.

Usage:
    python docs/compliance/soc2_controls.py > docs/compliance/soc2_evidence.json
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime

# ponytail: inline the enum values rather than importing (avoids needing the
# full fany_config dependency chain just to generate a compliance report)
AUDIT_EVENT_TYPES = [
    "document.ingested",
    "document.classified",
    "document.anonymised",
    "entity.extracted",
    "edge.written",
    "ifrs.normalised",
    "rule.fired",
    "rule.release.activated",
    "feedback.received",
    "run.started",
    "run.finished",
    "run.interrupted",
    "agent.dispatched",
    "agent.completed",
    "model.assumption",
    "model.run",
    "audit.exported",
    "feedback.recorded",
    "auth.login.success",
    "auth.login.failed",
    "auth.login.locked",
    "auth.password.changed",
    "auth.password.reset",
    "auth.mfa.enabled",
    "auth.mfa.disabled",
    "auth.logout",
    "user.invited",
    "user.deactivated",
    "user.role_changed",
    "user.password_reset",
    "organization.created",
    "organization.credits_adjusted",
    "organization.tier_changed",
    "feature.enabled",
    "feature.disabled",
    "feature.override_set",
    "system.maintenance_enabled",
    "system.maintenance_disabled",
]

# Trust Service Criteria (TSC) categories and control objectives
TSC_CONTROLS: dict[str, dict[str, str]] = {
    "CC1": {
        "name": "Control Environment",
        "description": "The entity demonstrates a commitment to integrity and ethical values.",
    },
    "CC2": {
        "name": "Communication and Information",
        "description": "The entity internally and externally communicates information necessary to achieve objectives.",
    },
    "CC6": {
        "name": "Logical and Physical Access Controls",
        "description": "The entity restricts logical and physical access to authorized personnel.",
    },
    "CC7": {
        "name": "System Operations",
        "description": "The entity detects and monitors anomalies that indicate risks to objectives.",
    },
    "CC8": {
        "name": "Change Management",
        "description": "The entity authorizes, designs, develops, configures, documents, tests, approves, and implements changes.",
    },
}

# Mapping: event -> list of TSC control IDs it provides evidence for
EVENT_TO_CONTROLS: dict[str, list[str]] = {
    # CC6 — Logical Access
    "auth.login.success": ["CC6"],
    "auth.login.failed": ["CC6", "CC7"],
    "auth.login.locked": ["CC6", "CC7"],
    "auth.password.changed": ["CC6"],
    "auth.password.reset": ["CC6"],
    "auth.mfa.enabled": ["CC6"],
    "auth.mfa.disabled": ["CC6"],
    "auth.logout": ["CC6"],
    "user.invited": ["CC6", "CC1"],
    "user.deactivated": ["CC6"],
    "user.role_changed": ["CC6", "CC1"],
    "user.password_reset": ["CC6"],
    # CC1 — Control Environment
    "organization.created": ["CC1"],
    "organization.credits_adjusted": ["CC1"],
    "organization.tier_changed": ["CC1"],
    "feature.enabled": ["CC1", "CC8"],
    "feature.disabled": ["CC1", "CC8"],
    "feature.override_set": ["CC1", "CC8"],
    # CC7 — System Operations
    "document.ingested": ["CC7"],
    "document.classified": ["CC7"],
    "document.anonymised": ["CC7"],
    "entity.extracted": ["CC7"],
    "edge.written": ["CC7"],
    "ifrs.normalised": ["CC7"],
    "run.started": ["CC7"],
    "run.finished": ["CC7"],
    "run.interrupted": ["CC7"],
    "agent.dispatched": ["CC7"],
    "agent.completed": ["CC7"],
    "model.assumption": ["CC7"],
    "model.run": ["CC7"],
    "system.maintenance_enabled": ["CC7", "CC2"],
    "system.maintenance_disabled": ["CC7", "CC2"],
    # CC8 — Change Management
    "rule.fired": ["CC8", "CC7"],
    "rule.release.activated": ["CC8"],
    # CC2 — Communication
    "audit.exported": ["CC2"],
    "feedback.received": ["CC2", "CC7"],
    "feedback.recorded": ["CC2", "CC7"],
}


def generate_report() -> dict:
    """Generate the SOC 2 control mapping report."""
    # Build control -> events reverse mapping
    control_coverage: dict[str, list[str]] = {ctrl: [] for ctrl in TSC_CONTROLS}
    unmapped_events: list[str] = []

    for event in AUDIT_EVENT_TYPES:
        controls = EVENT_TO_CONTROLS.get(event)
        if controls:
            for ctrl in controls:
                control_coverage[ctrl].append(event)
        else:
            unmapped_events.append(event)

    report = {
        "report_type": "SOC 2 Type II Evidence Pack",
        "generated_at": datetime.now(UTC).isoformat(),
        "framework": "AICPA Trust Service Criteria (2017)",
        "controls": {},
        "coverage_summary": {},
        "unmapped_events": unmapped_events,
        "gaps": [],
    }

    for ctrl_id, ctrl_meta in TSC_CONTROLS.items():
        events = control_coverage[ctrl_id]
        report["controls"][ctrl_id] = {
            "name": ctrl_meta["name"],
            "description": ctrl_meta["description"],
            "evidence_events": events,
            "event_count": len(events),
            "status": "covered" if events else "gap",
        }

    total = len(AUDIT_EVENT_TYPES)
    mapped = total - len(unmapped_events)
    report["coverage_summary"] = {
        "total_event_types": total,
        "mapped_to_controls": mapped,
        "unmapped": len(unmapped_events),
        "coverage_percent": round(mapped / total * 100, 1) if total else 0,
        "controls_with_evidence": sum(
            1 for c in report["controls"].values() if c["status"] == "covered"
        ),
        "controls_total": len(TSC_CONTROLS),
    }

    # Identify gaps
    for ctrl_id, ctrl_data in report["controls"].items():
        if ctrl_data["status"] == "gap":
            report["gaps"].append(
                {
                    "control": ctrl_id,
                    "name": ctrl_data["name"],
                    "recommendation": f"Add audit events covering {ctrl_data['description']}",
                }
            )

    return report


if __name__ == "__main__":
    report = generate_report()
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
