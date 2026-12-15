"""Module registry: the only place where the core learns about the modules.

Each module package exposes `MODULE = ModuleSpec(...)`. The core uses the specs to build the
navigation, the onboarding (which sections exist, which setup page each has), the dashboard
(summary providers) and the database (schemas). Adding a new module = one new package + one line
in app/modules/__init__.py. Removing one never breaks the core.
"""
from dataclasses import dataclass, field
from typing import Callable, Optional

from flask import g, jsonify, redirect, request, session, url_for

from . import models


@dataclass
class ModuleSpec:
    key: str
    title: str                      # full name, e.g. "التغذية واللياقة"
    short: str                      # short name for the mobile tab bar
    icon: str                       # icon id in the sprite
    tint: str                       # css class suffix: section colour
    description: str
    blueprint_factory: Callable     # () -> Blueprint
    url_prefix: str
    home_endpoint: str
    setup_endpoint: Optional[str] = None
    is_setup_done: Callable = lambda uid: True
    summary: Optional[Callable] = None          # (uid) -> dict for the dashboard
    init_schema: Optional[Callable] = None      # (sqlite connection) -> None
    schema_version: int = 1
    cleanup: Optional[Callable] = None          # (connection, uid) -> delete this user's rows
    parent: Optional[str] = None                # part of another section (shown as a tab inside it)
    tabs: list = field(default_factory=list)    # [(endpoint, label, icon)] sub navigation of the section
    setup_blurb: str = ""                       # shown in onboarding when the section is picked
    open_endpoints: tuple = ()                  # endpoints reachable before setup is finished

    @property
    def is_section(self):
        return self.parent is None


class Registry:
    def __init__(self):
        self.modules = []

    def add(self, spec):
        if any(m.key == spec.key for m in self.modules):
            raise ValueError(f"duplicate module {spec.key}")
        self.modules.append(spec)

    def get(self, key):
        return next((m for m in self.modules if m.key == key), None)

    @property
    def sections(self):
        return [m for m in self.modules if m.is_section]

    def children(self, key):
        return [m for m in self.modules if m.parent == key]

    def section_of(self, key):
        m = self.get(key)
        return self.get(m.parent) if m and m.parent else m


registry = Registry()
logout_hooks = []          # callables run when a user logs out (e.g. a module clears device state)


def enabled(uid, key):
    """A child module is enabled when its section is enabled."""
    m = registry.get(key)
    if m is None:
        return False
    return models.module_state(uid, m.parent or m.key)["enabled"]


def guard(key):
    """before_request hook for a module blueprint: login, onboarding, enabled section, own setup."""
    if request.endpoint in (None, "static") or request.endpoint.endswith(".static"):
        return None
    wants_json = request.path.split("/")[2:3] == ["api"] or request.accept_mimetypes.best == "application/json"
    if not g.user:
        if wants_json:
            return jsonify({"error": "سجل دخولك الأول", "code": "auth"}), 401
        return redirect(url_for("auth.login", next=request.full_path))
    if not g.user["onboarded"] and not wants_json and not session.get("onboarding"):
        return redirect(url_for("onboarding.start"))
    spec = registry.get(key)
    section = registry.get(spec.parent) if spec.parent else spec
    if not models.module_state(g.user["id"], section.key)["enabled"]:
        if wants_json:
            return jsonify({"error": "القسم ده مش مفعّل", "code": "disabled"}), 403
        return redirect(url_for("account.enable_module", key=section.key, next=request.path))
    g.module = spec
    g.section = section
    if spec.setup_endpoint and request.endpoint not in (spec.setup_endpoint, *spec.open_endpoints):
        if not spec.is_setup_done(g.user["id"]):
            if wants_json:
                return jsonify({"error": "كمّل إعداد القسم الأول", "code": "setup"}), 409
            return redirect(url_for(spec.setup_endpoint))
    return None


def after_setup(key, default_endpoint):
    """Where to go after a module's setup page is saved: next onboarding step, or the module home."""
    models.set_module(g.user["id"], registry.section_of(key).key, setup_done=True)
    if session.get("onboarding"):
        return redirect(url_for("onboarding.next_setup"))
    return redirect(url_for(default_endpoint))
