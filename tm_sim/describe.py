"""Le descrizioni in parole di carte, mosse, caselle e giocatori.

Le usano la finestra (tm_sim/gui), il copilota e insegna.py.
"""

from tm_sim.actions import Action, ActionType
from tm_sim.board import Board, Bonus, Space, SpaceType, TileType
from tm_sim.card_data import PRELUDE_CARDS
from tm_sim.card_list import CARDS_BY_NAME
from tm_sim.cards import Tag
from tm_sim.corporations import CORPORATIONS_BY_NAME, Corporation
from tm_sim.game import NOBODY, Game
from tm_sim.milestones import (
    AWARDS,
    AWARDS_BY_NAME,
    MAX_AWARDS,
    MAX_MILESTONES,
    MILESTONE_COST,
    MILESTONES,
    MILESTONES_BY_NAME,
)
from tm_sim.state import Player, Resource

PRELUDES_BY_NAME = {p.name: p for p in PRELUDE_CARDS}


RESOURCE_LABELS = {
    Resource.MEGACREDITS: "M€",
    Resource.STEEL: "Acciaio",
    Resource.TITANIUM: "Titanio",
    Resource.PLANTS: "Piante",
    Resource.ENERGY: "Energia",
    Resource.HEAT: "Calore",
}


def describe_corporation(corp: Corporation) -> str:
    extras = [f"{corp.starting_megacredits} M€"]
    extras += [f"{n:+d} prod. {r.value}" for r, n in corp.production.items()]
    extras += [f"{n} {r.value}" for r, n in corp.resources.items()]
    if corp.tags:
        extras.append("tag: " + ", ".join(t.value for t, n in corp.tags.items() for _ in range(n)))
    return f"{corp.name} ({', '.join(extras)}) – {corp.description}"


def describe_player(game: Game, player: Player, show_hand: bool) -> str:
    corp = f" [{player.corporation.name}]" if player.corporation else ""
    lines = [f"  {player.name}{corp}: TR {player.terraform_rating}, "
             f"foreste {player.greeneries}, città {player.cities}, "
             f"carte giocate {len(player.played)}, in mano {len(player.hand)}, "
             f"punti {game.score(player)}"]
    if show_hand and player.corporation:
        lines.append(f"    Potere: {player.corporation.description}")
    for resource, label in RESOURCE_LABELS.items():
        lines.append(f"    {label:<8} {player.resources[resource]:>3}"
                     f"   (produzione {player.production[resource]:+d})")
    tags = [f"{tag.value} {player.tag_count(tag)}" for tag in Tag if player.tag_count(tag)]
    if tags:
        lines.append("    Tag: " + ", ".join(tags))
    blue = []
    for card in player.active_cards():
        stored = player.card_resources.get(card.name, 0)
        extra = f" ({stored} {card.resource_type.value})" if card.resource_type else ""
        blue.append(card.name + extra)
    if blue:
        lines.append("    Carte blu: " + ", ".join(blue))
    if show_hand and player.hand:
        lines.append("    Mano:")
        lines.extend(f"      - {card.describe()}" for card in player.hand)
    return "\n".join(lines)


BONUS_CODES = {Bonus.STEEL: "s", Bonus.TITANIUM: "t", Bonus.PLANT: "p", Bonus.CARD: "c"}
SPECIAL_CODES = {
    TileType.CAPITAL: "Ca", TileType.COMMERCIAL_DISTRICT: "Cd", TileType.ECOLOGICAL_ZONE: "Ez",
    TileType.LAVA_FLOWS: "Lf", TileType.MINING_AREA: "Ma", TileType.MINING_RIGHTS: "Mr",
    TileType.MOHOLE_AREA: "Mo", TileType.NATURAL_PRESERVE: "Np", TileType.NUCLEAR_ZONE: "Nz",
    TileType.RESTRICTED_AREA: "Ra", TileType.INDUSTRIAL_CENTER: "Ic",
}


def space_label(space: Space) -> str:
    """4 caratteri per casella.
    Vuote: bonus (s acciaio, t titanio, p pianta, c carta), ~ ai lati = casella oceano.
    Occupate: ≈≈ oceano, C+iniziale città, F+iniziale foresta. NC = riservata,
    R+iniziale = riservata a quel giocatore (Land Claim)."""
    if space.tile is TileType.OCEAN:
        return " ≈≈ "
    if space.tile is TileType.CITY:
        return f" C{space.owner[0]} "
    if space.tile is TileType.GREENERY:
        return f" F{space.owner[0]} "
    if space.tile is not None:                     # tessera speciale
        return f"{SPECIAL_CODES[space.tile]}{space.owner[0]} "
    if space.reserved:
        return " NC "
    if space.claimed_by:                           # segnalino di Land Claim
        return f" R{space.claimed_by[0]} "
    code = "".join(BONUS_CODES[b] for b in space.bonuses) or "·"
    if space.type is SpaceType.OCEAN:
        return f"~{code:^2}~"
    return f"{code:^4}"


def render_board(board: Board) -> str:
    rows = board.rows()
    longest = max(len(row) for row in rows)
    lines = []
    for row in rows:
        indent = " " * (2 * (longest - len(row)))
        cells = "".join(f"[{space_label(s)}]" for s in row)
        lines.append(f"  {row[0].row}  {indent}{cells}")
    off_map = [s for s in board.spaces.values() if not s.on_mars and s.tile]
    if off_map:
        lines.append("  Nello spazio: " + ", ".join(
            f"{s.id} [città di {s.owner}]" for s in off_map))
    lines.append("  Legenda: Ca Capital, Cd Commercial District, Ez Ecological Zone, "
                 "Lf Lava Flows, Ma/Mr Mining Area/Rights, Mo Mohole, Np Natural Preserve, "
                 "Nz Nuclear Zone, Ra Restricted Area, Ic Industrial Center, "
                 "R+iniziale casella riservata (Land Claim)")
    return "\n".join(lines)


def describe_space(board: Board, space: Space) -> str:
    bonuses = ", ".join(b.value for b in space.bonuses) or "nessun bonus"
    oceans = board.adjacent_oceans(space)
    extra = f", +{2 * oceans} M€ per {oceans} oceani vicini" if oceans else ""
    volcanic = ", vulcano" if space.volcanic else ""
    return f"casella {space.id} ({bonuses}{extra}{volcanic})"


def describe_milestones_and_awards(game: Game) -> str:
    claimed = game.state.claimed_milestones
    milestones = ", ".join(
        f"{m.name} ({m.description})" + (f" → {claimed[m.name]}" if m.name in claimed else "")
        for m in MILESTONES)
    funded = game.state.funded_awards
    awards = ", ".join(
        f"{a.name} ({a.description})" + (" → finanziato" if a.name in funded else "")
        for a in AWARDS)
    cost = game.next_award_cost()
    cost_text = f"prossimo costa {cost} M€" if cost else "esauriti"
    return (f"  Traguardi [{len(claimed)}/{MAX_MILESTONES}]: {milestones}\n"
            f"  Riconoscimenti [{len(funded)}/{MAX_AWARDS}, {cost_text}]: {awards}")


def describe_payment(payment) -> str:
    """Es. "paghi 6 M€ + 2 acciaio"."""
    parts = [f"{payment.megacredits} M€"] if payment.megacredits or not (
        payment.steel or payment.titanium or payment.heat or payment.microbes) else []
    for amount, what in [(payment.steel, "acciaio"), (payment.titanium, "titanio"),
                         (payment.heat, "calore"), (payment.microbes, "microbi")]:
        if amount:
            parts.append(f"{amount} {what}")
    return "paghi " + " + ".join(parts)


def describe_action(game: Game, action: Action) -> str:
    """Testo dettagliato di una mossa, per i sottomenu."""
    player = game.current_player
    if action.type is ActionType.PLAY_CARD:
        card = CARDS_BY_NAME[action.card]
        cost = game.card_cost(player, card)
        discount = f" [scontata a {cost} M€]" if cost != card.cost else ""
        payment = game.card_payment(player, card, action.payment)
        return f"{card.describe()}{discount}  →  {describe_payment(payment)}"
    if action.type is ActionType.CARD_ACTION and action.card in CARDS_BY_NAME:
        card = CARDS_BY_NAME[action.card]
        alternative = card.actions[int(action.target)]
        text = f"{card.name}: {alternative.describe(card.resource_type)}"
        if action.option:
            text += f" [{action.option.replace(':', ': ')}]"
        if alternative.spend.get(Resource.MEGACREDITS):
            payment = game.action_payment(player, alternative, None, action.payment)
            text += f"  →  {describe_payment(payment)}"
        return text
    if action.type is ActionType.CHOOSE_EFFECT:
        pending = game.pending_choices[0]
        alternative = pending.alternatives[int(action.target)]
        text = alternative.describe(pending.card.resource_type)
        return f"{text} → su {action.option}" if action.option else text
    if action.type in (ActionType.SELL_CARD, ActionType.KEEP_CARD, ActionType.DRAFT_CARD):
        return CARDS_BY_NAME[action.card].describe()
    if action.type is ActionType.STOP_SELLING:
        return "basta così"
    if action.type is ActionType.SKIP_BONUS_PLAY:
        return "non giocare nessuna carta"
    if action.type is ActionType.CHOOSE_CORPORATION:
        return describe_corporation(CORPORATIONS_BY_NAME[action.card])
    if action.type in (ActionType.KEEP_PRELUDE, ActionType.PLAY_PRELUDE):
        return PRELUDES_BY_NAME[action.card].describe()
    if action.type is ActionType.DISCARD_PRELUDE:
        return f"{action.type.value}: {action.card}"
    if action.type is ActionType.ATTACK:
        if action.target == NOBODY:
            return "nessuno (rinuncio)"
        kind, card = game.pending_attacks[0]
        target = next(p for p in game.state.players if p.name == action.target)
        amount = game.attack_amount(kind, card, target, action.option or "")
        verb = "riduci la produzione di" if kind == "production" else (
            "ruba" if card.raid_steals else "togli")
        what = (action.option or "").replace(":", " da ")
        return f"{target.name}: {verb} {amount} {what}"
    if action.type is ActionType.FIRST_ACTION:
        first = CORPORATIONS_BY_NAME[action.card].first_action.value
        return f"{first}: {action.target}" if action.target else first
    if action.type is ActionType.CLAIM_MILESTONE:
        milestone = MILESTONES_BY_NAME[action.target]
        return f"{milestone.name} ({milestone.description}) – {MILESTONE_COST} M€"
    if action.type is ActionType.FUND_AWARD:
        award = AWARDS_BY_NAME[action.target]
        return f"{award.name} ({award.description}) – {game.next_award_cost()} M€"
    return str(action)
