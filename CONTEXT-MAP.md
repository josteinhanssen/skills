# Context Map

## Contexts

Decisions for every context are in `docs/adr/`.

- [Deliver](./CONTEXT.md): the `deliver` and `pursue` skills, which build tickets and drive goals to an environment.
- [Assistant](./skills/personal/CONTEXT.md): the `assist` skill, a long-running session that keeps the user's agenda from what they tell it and from the sources it reads.

## Relationships

- **Deliver → Assistant**: the assistant reads goal sessions' state. Each open question of a goal that isn't done becomes a to-do whose source is that goal, until the user answers it in the goal session; a promotion ready and a goal completely blocked are open questions too. The assistant never answers a goal session for the user. Deliver and pursue don't know the assistant exists.
