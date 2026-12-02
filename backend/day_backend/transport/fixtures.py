"""Fictional fixture display metadata for B01 connected-slice development/testing.

Replaces placeholder users/movies/theatres DB tables while keeping schemas
strictly additive. Public profile projections expose name and age only.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FixtureMeetupDisplay:
    title: str
    venue: str


@dataclass(frozen=True)
class FixtureActorDisplay:
    display_name: str
    age: int | None


@dataclass(frozen=True)
class FixtureCatalog:
    meetups_by_ref: dict[tuple[str, str], FixtureMeetupDisplay] = field(default_factory=dict)
    actors_by_id: dict[str, FixtureActorDisplay] = field(default_factory=dict)

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> FixtureMeetupDisplay:
        match = self.meetups_by_ref.get((movie_id, theatre_id))
        if match is not None:
            return match
        return FixtureMeetupDisplay(
            title=f"Fixture screening ({movie_id})",
            venue=f"Fixture venue ({theatre_id})",
        )

    def resolve_actor(self, actor_id: str) -> FixtureActorDisplay:
        match = self.actors_by_id.get(actor_id)
        if match is not None:
            return match
        return FixtureActorDisplay(display_name="Member", age=25)


DEFAULT_FIXTURE_CATALOG = FixtureCatalog(
    meetups_by_ref={
        ("movie-glass-comet", "theatre-lantern-hall"): FixtureMeetupDisplay(
            title="The Glass Comet",
            venue="Lantern Hall",
        ),
        ("movie-silent-atlas", "theatre-meridian"): FixtureMeetupDisplay(
            title="Silent Atlas",
            venue="Meridian Courtyard",
        ),
        ("movie-paper-harbour", "theatre-old-cinema"): FixtureMeetupDisplay(
            title="Paper Harbour",
            venue="Old Cinema Terrace",
        ),
        ("movie-1", "theatre-1"): FixtureMeetupDisplay(
            title="The Glass Comet",
            venue="Lantern Hall",
        ),
    },
    actors_by_id={
        "org-mira-1": FixtureActorDisplay("Mira Sol", 31),
        "org-arjun-1": FixtureActorDisplay("Arjun Sen", 29),
        "org-kavya-1": FixtureActorDisplay("Kavya Rao", 27),
        "org-demo-1": FixtureActorDisplay("Mira Sol", 31),
        "host-1": FixtureActorDisplay("Mira Sol", 31),
        "guest-demo-1": FixtureActorDisplay("Aarav Mehta", 28),
        "guest-demo-2": FixtureActorDisplay("Nisha Verma", 26),
        "guest-1": FixtureActorDisplay("Aarav Mehta", 28),
        "guest-2": FixtureActorDisplay("Nisha Verma", 26),
    },
)
