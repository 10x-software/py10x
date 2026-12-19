# `core_10x` development decisions

Dated design decisions in `core_10x`: the problem, what was decided and why, and what was rejected. Newest first.
What changed for users is in [`CHANGELOG.md`](../CHANGELOG.md).

---

## 2026-12-18: The class of an ID trait's value in the ID

**Problem.** A traitable's ID has one part per ID trait: what the trait's `to_id` gives for its value. For a trait of
a `Nucleus` class (a traitable, an `RDate`) that part was the value's own ID without its class, though `serialize`
records the class of a value that is an instance of a subclass of the trait's class. Two objects whose ID values
differed only by class got the same ID and were one object: e.g. one for a `CcyForward` and one for a
`CcyForwardFunded` with the same ID, in a trait declared as `FinInstrument`. For an `Any` trait the part was
`str(value)`, so `1`, `'1'` and a traitable with the ID `1` gave the same ID.

**Decided.** If two values serialize differently, their ID parts differ.

- `nucleus_trait` holds the rule, for the ID and for serialization. `value_class_id` decides when a value has its
  class: when it isn't of the trait's own class. `to_id` asks it; `serialize` makes the same test but leaves the class
  id to `Nucleus.serialize_any`, which finds it only once the value is known to be embeddable. It is there, not on
  `traitable_trait`, for that parity; no non-traitable case is known where it matters.
- `nucleus_trait.join_class_id` writes `<class id>~<ID>` and escapes `%`, `~` and `^` in the ID, for an ID part and
  for a traitable's reference (`_pack_xref`). Without the escaping, a value of the trait's own class can give a
  subclass value's part: where `of` is the only ID trait of `Neg`, `Neg(of = SubNeg(...))` has that `SubNeg`'s part
  as its own ID.
- An `Any` trait may not be an ID trait: the class fails at definition (`any_trait.check_integrity`). An `ID_LIKE`
  one is not in the ID and is allowed.

**Rejected.**

- The class in every `Any` ID part (`builtins/int~1`), with the ID that an ID trait of the value's class writes:
  written first, then dropped. No real use case exists, and one that comes up can use an `ID_LIKE` `Any` trait with
  an ID trait whose getter extracts the proper ID from it.


**Consequences.** Stored IDs change for an ID trait of a `Nucleus` class, in practice a traitable, that holds a
subclass instance or a value whose own ID has `%`, `~` or `^`. In `xxcommon`, `xx_fin` and the downstream finance
packages no stored data has the first; stored IDs were not searched for those characters. No class there declares an
`Any` ID trait. The class that goes into an ID needs a stable class id for the object to be constructed: not one
from `__main__`, a function or `runtime()`.
Tests: "The class of a value in its ID part" in [`unit_tests/test_traitable_id.py`](unit_tests/test_traitable_id.py).
