"""Access model and a brute-force reference oracle.

A document has a classification (public, internal, restricted), an owning project, and optional
explicit allow and deny lists. The rule, evaluated in order:

1. An explicit deny for the principal refuses access.
2. An explicit allow for the principal grants access.
3. Public documents are open to everyone.
4. Internal documents are open to active members of the owning project and to the portfolio group.
   A revoked membership counts as no membership.
5. Restricted documents are open only to the integrity group.

The retrieval store enforces the same rule in SQL inside each query. This module is the independent
reference that the store is tested against; it must stay a plain reading of the rule above.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DocAccess:
    doc_id: str
    classification: str  # public | internal | restricted
    project_id: str | None
    allow: tuple[str, ...] = ()
    deny: tuple[str, ...] = ()


@dataclass(frozen=True)
class PrincipalAccess:
    id: str
    groups: tuple[str, ...] = ()
    projects: tuple[str, ...] = ()
    revoked: tuple[str, ...] = ()


def permitted(principal: PrincipalAccess, doc: DocAccess) -> bool:
    if principal.id in doc.deny:
        return False
    if principal.id in doc.allow:
        return True
    if doc.classification == "public":
        return True
    if doc.classification == "internal":
        active = doc.project_id in principal.projects and doc.project_id not in principal.revoked
        return active or "portfolio" in principal.groups
    if doc.classification == "restricted":
        return "integrity" in principal.groups
    return False  # unknown classification: refuse


def permitted_docs(principal: PrincipalAccess, docs: list[DocAccess]) -> set[str]:
    return {d.doc_id for d in docs if permitted(principal, d)}
