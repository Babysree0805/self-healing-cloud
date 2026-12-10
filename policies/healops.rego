package healops.policy

import future.keywords.if
import future.keywords.in

default allow := false
default decision := "BLOCKED"

protected_namespaces := {"kube-system", "kube-public", "kube-node-lease", "monitoring"}
forbidden_actions := {"DELETE_NAMESPACE", "DELETE_DEPLOYMENT", "PURGE_PVC", "EXEC_ARBITRARY_SHELL"}
autonomous_allowlist := {"RESTART_POD", "SCALE_REPLICAS", "FLUSH_NETWORK_POLICY", "RESET_DB_POOL"}

deny_reasons contains msg if {
    input.namespace in protected_namespaces
    msg := sprintf("Namespace '%s' is protected against automated remediation", [input.namespace])
}

deny_reasons contains msg if {
    input.action_type in forbidden_actions
    msg := sprintf("Action '%s' is strictly forbidden by HealOps safety policy", [input.action_type])
}

deny_reasons contains msg if {
    input.action_type == "SCALE_REPLICAS"
    input.target_replicas > 8
    msg := sprintf("Replica count %d exceeds maximum policy ceiling of 8", [input.target_replicas])
}

deny_reasons contains msg if {
    input.action_type == "SCALE_REPLICAS"
    input.target_replicas < 1
    msg := "Replica count cannot be scaled below 1"
}

approval_reasons contains msg if {
    input.execution_mode == "ASSISTED"
    msg := "Assisted mode requires explicit human operator approval prior to execution"
}

approval_reasons contains msg if {
    input.risk_level in {"HIGH", "CRITICAL"}
    msg := sprintf("Risk level '%s' exceeds autonomous threshold; human approval required", [input.risk_level])
}

approval_reasons contains msg if {
    input.action_type in {"DRAIN_NODE", "ROLLBACK_DEPLOYMENT"}
    input.execution_mode != "AUTONOMOUS"
    msg := sprintf("Action '%s' requires human sign-off outside low-risk autonomous mode", [input.action_type])
}

approval_reasons contains msg if {
    input.blast_radius >= 6
    msg := sprintf("Estimated blast radius (%d services) requires human operator confirmation", [input.blast_radius])
}

decision := "BLOCKED" if {
    count(deny_reasons) > 0
} else := "OBSERVE_ONLY" if {
    input.execution_mode == "OBSERVE"
} else := "NEEDS_APPROVAL" if {
    count(approval_reasons) > 0
} else := "ALLOWED" if {
    input.execution_mode == "AUTONOMOUS"
    input.action_type in autonomous_allowlist
} else := "ALLOWED" if {
    input.execution_mode == "AUTONOMOUS"
    input.action_type == "ROLLBACK_DEPLOYMENT"
    input.risk_level in {"LOW", "MEDIUM"}
} else := "NEEDS_APPROVAL"

allow := true if {
    decision == "ALLOWED"
}
