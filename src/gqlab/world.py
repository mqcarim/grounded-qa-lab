"""Seeded generator for a fictional public-infrastructure project portfolio.

Every name, place, amount and country here is invented. The world is the ground truth that the
corpus is rendered from and that gold answers are computed from.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field

SYLLABLES = [
    "ka", "ro", "ven", "dor", "ali", "mer", "tash", "quin", "bel", "osa", "run", "gal",
    "tir", "em", "sol", "var", "nik", "zel", "pra", "hum", "lor", "ost", "dra", "fen",
]  # fmt: skip

COUNTRIES = ["Aster", "Belmora", "Calden", "Dravia", "Estor", "Fenmark"]

SECTOR_ASSETS = {
    "transport": ["Ring Road", "Rail Corridor", "Bridge Rehabilitation", "Port Access Road"],
    "water": ["Water Supply", "Wastewater Treatment", "Irrigation Modernisation", "Flood Defence"],
    "energy": ["Solar Park", "Grid Interconnector", "Substation Upgrade", "Wind Farm"],
    "urban": ["Urban Mobility", "Bus Rapid Transit", "Market Redevelopment"],
    "digital": ["Broadband Backbone", "Data Exchange Platform"],
}

CONTRACTOR_SUFFIXES = [
    "Construction", "Engineering Group", "Infrastructure Partners", "Civil Works",
    "Consulting Engineers", "Builders", "Power Systems", "Hydro Services",
]  # fmt: skip

SITE_KINDS = ["Yard", "Junction", "Station", "Intake", "Depot", "Crossing"]

RATINGS = [
    "satisfactory",
    "moderately satisfactory",
    "moderately unsatisfactory",
    "unsatisfactory",
]

CONTRACT_KINDS = ["works", "goods", "consulting"]


@dataclass(frozen=True)
class Region:
    id: str
    name: str


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    sector: str
    region_id: str
    approval_year: int
    amount_m: float
    safeguard_category: str


@dataclass(frozen=True)
class Contractor:
    id: str
    name: str
    country: str
    abbr: str
    short: str
    typo: str

    def forms(self) -> list[str]:
        """Every surface form the corpus may use for this contractor."""
        return [self.name, self.abbr, self.short, self.typo]


@dataclass(frozen=True)
class Contract:
    id: str
    project_id: str
    contractor_id: str
    kind: str
    year: int
    value_m: float
    surface: str  # the name form used in the contract summary


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    project_id: str
    contract_id: str


@dataclass(frozen=True)
class Disbursement:
    id: str
    contract_id: str
    quarter: str
    amount_m: float


@dataclass(frozen=True)
class SafeguardReview:
    project_id: str
    year: int
    rating: str


@dataclass(frozen=True)
class IntegrityReferral:
    project_id: str
    reference: str


@dataclass(frozen=True)
class Principal:
    id: str
    groups: tuple[str, ...]
    projects: tuple[str, ...]  # active project memberships
    revoked: tuple[str, ...]  # memberships that were revoked


@dataclass
class World:
    seed: int
    regions: list[Region] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    contractors: list[Contractor] = field(default_factory=list)
    contracts: list[Contract] = field(default_factory=list)
    sites: list[Site] = field(default_factory=list)
    disbursements: list[Disbursement] = field(default_factory=list)
    reviews: list[SafeguardReview] = field(default_factory=list)
    referrals: list[IntegrityReferral] = field(default_factory=list)
    principals: list[Principal] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    # Lookups used by the corpus and question generators.
    def project(self, pid: str) -> Project:
        return next(p for p in self.projects if p.id == pid)

    def contractor(self, kid: str) -> Contractor:
        return next(k for k in self.contractors if k.id == kid)

    def contract(self, cid: str) -> Contract:
        return next(c for c in self.contracts if c.id == cid)

    def region(self, rid: str) -> Region:
        return next(r for r in self.regions if r.id == rid)


def _word(rng: random.Random, syllables: int, used: set[str]) -> str:
    while True:
        w = "".join(rng.choice(SYLLABLES) for _ in range(syllables)).capitalize()
        if w not in used and len(w) >= 4:
            used.add(w)
            return w


def _typo(rng: random.Random, word: str) -> str:
    """Drop one interior character of the first word, a common transcription error."""
    head, _, rest = word.partition(" ")
    i = rng.randrange(1, len(head) - 1)
    head = head[:i] + head[i + 1 :]
    return f"{head} {rest}".strip()


def generate_world(
    seed: int,
    n_regions: int = 8,
    n_projects: int = 40,
    n_contractors: int = 30,
    n_referrals: int = 8,
) -> World:
    rng = random.Random(seed)
    used: set[str] = set()
    w = World(seed=seed)

    w.regions = [Region(f"R{i + 1:02d}", _word(rng, 2, used)) for i in range(n_regions)]

    names: set[str] = set()
    for i in range(n_projects):
        sector = rng.choice(sorted(SECTOR_ASSETS))
        while True:
            name = f"{_word(rng, 2, used)} {rng.choice(SECTOR_ASSETS[sector])}"
            if name not in names:
                names.add(name)
                break
        w.projects.append(
            Project(
                id=f"P{i + 1:03d}",
                name=name,
                sector=sector,
                region_id=rng.choice(w.regions).id,
                approval_year=rng.randint(2016, 2024),
                amount_m=round(rng.uniform(20, 600), 1),
                safeguard_category=rng.choice(["A", "B", "B", "C"]),
            )
        )

    abbrs: set[str] = set()
    for i in range(n_contractors):
        while True:
            base = _word(rng, rng.choice([2, 3]), used)
            suffix = rng.choice(CONTRACTOR_SUFFIXES)
            name = f"{base} {suffix}"
            abbr = "".join(part[0] for part in name.split()).upper()
            if abbr not in abbrs and len(base) >= 5:
                abbrs.add(abbr)
                break
        short = f"{base} {suffix.split()[0]}" if " " in suffix else base
        w.contractors.append(
            Contractor(
                id=f"K{i + 1:03d}",
                name=name,
                country=rng.choice(COUNTRIES),
                abbr=abbr,
                short=short,
                typo=_typo(rng, name),
            )
        )

    c_idx = 0
    s_idx = 0
    d_idx = 0
    for p in w.projects:
        kinds = ["works"] + [rng.choice(CONTRACT_KINDS) for _ in range(rng.randint(1, 3))]
        project_contracts = []
        for kind in kinds:
            c_idx += 1
            k = rng.choice(w.contractors)
            surface = rng.choices(k.forms(), weights=[5, 2, 2, 1])[0]
            c = Contract(
                id=f"C{c_idx:04d}",
                project_id=p.id,
                contractor_id=k.id,
                kind=kind,
                year=p.approval_year + rng.randint(0, 3),
                value_m=round(rng.uniform(0.5, 80), 1),
                surface=surface,
            )
            w.contracts.append(c)
            project_contracts.append(c)

            for _ in range(rng.randint(1, 5)):
                d_idx += 1
                year = c.year + rng.randint(0, 2)
                w.disbursements.append(
                    Disbursement(
                        id=f"D{d_idx:04d}",
                        contract_id=c.id,
                        quarter=f"{year}-Q{rng.randint(1, 4)}",
                        amount_m=round(rng.uniform(0.05, c.value_m / 3), 2),
                    )
                )

        works = [c for c in project_contracts if c.kind == "works"]
        for _ in range(rng.randint(1, 3)):
            s_idx += 1
            w.sites.append(
                Site(
                    id=f"S{s_idx:03d}",
                    name=f"{_word(rng, 2, used)} {rng.choice(SITE_KINDS)}",
                    project_id=p.id,
                    contract_id=rng.choice(works).id,
                )
            )

        if rng.random() < 0.85:
            w.reviews.append(
                SafeguardReview(p.id, p.approval_year + rng.randint(1, 3), rng.choice(RATINGS))
            )

    for p in rng.sample(w.projects, n_referrals):
        letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
        w.referrals.append(IntegrityReferral(p.id, f"IR-{rng.randrange(10000, 99999)}-{letters}"))

    pids = [p.id for p in w.projects]
    shuffled = rng.sample(pids, len(pids))
    north, south = shuffled[:10], shuffled[10:20]
    w.principals = [
        Principal("public_user", (), (), ()),
        Principal("team_north", (), tuple(sorted(north)), tuple(sorted(shuffled[20:22]))),
        Principal("team_south", (), tuple(sorted(south)), tuple(sorted(shuffled[22:24]))),
        Principal("analyst", ("portfolio",), (), ()),
        Principal("integrity_officer", ("integrity", "portfolio"), (), ()),
        Principal("auditor", (), (), ()),
    ]
    return w
