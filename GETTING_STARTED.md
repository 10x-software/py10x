# Getting Started with `py10x-core`

This guide covers the technical implementation and advanced usage of the py10x framework.

## Table of Contents

1. [What is `py10x-core`?](#whats-in-py10x-core)
2. [Installation](#installation)
3. [Core Concepts](#core-concepts)
4. [How Traitables Are Created](#how-traitables-are-created)
5. [Your First Traitable](#your-first-traitable)
6. [Getters, Setters, and Validation](#getters-setters-and-validation)
7. [Object Identification System](#object-identification-system)
8. [Storage and Regular Traits](#storage-and-regular-traits)
9. [Traitable Type Traits](#traitable-type-traits)
10. [Execution Modes and Control](#execution-modes-and-control)
11. [Traitable Store](#traitable-store)
12. [Relational Database (RelDb)](#relational-database-reldb)
13. [UI Framework Integration](#ui-framework-integration)
14. [Vault and Credential Management](#vault-and-credential-management)
15. [Advanced Features](#advanced-features)
16. [Configuration](#configuration)
17. [Basket and Bucket Facility](#basket-and-bucket-facility)
18. [Best Practices](#best-practices)
19. [Next Steps](#next-steps)

## What's in `py10x-core`?

The Traitable framework, dependency graph, storage integration, and Rio/Qt UI backends — see
[README.md](README.md) for the product overview.

## Installation

**Users:** `pip install py10x-core[rio]` or `pip install py10x-core[qt]` (see [INSTALLATION.md](INSTALLATION.md)).

**Contributors:** see [CONTRIBUTING.md](CONTRIBUTING.md#development-setup): `./xx-build init` builds
core and the in-tree C++ packages under `cxx10x/`, then plain `uv sync` / `uv run`.

## Core Concepts

### Traitables

Traitables are the fundamental data models in `py10x-core`. They are Python classes that inherit from `Traitable` and define typed attributes called "traits".

### Traits

Traits are typed attributes that can be:
- **Regular traits**: Stored and searchable (use `T()`)
- **Runtime traits**: Not stored or persisted; otherwise identical to `T()` (use `RT()` or omit)
- **Traitable store-side traits**: Stored, but written by the Traitable Store on `save()` rather than from client values (use `T(T.TS_TIME)` / `T(T.TS_USER)` — see [Traitable store-side traits](#traitable-store-side-traits))
- **ID traits**: Define traitable identity for global sharing (use `T(T.ID)` or `RT(T.ID)`)
- **ID_LIKE traits**: Helper traits that participate in ID construction indirectly (use `T(T.ID_LIKE)` or `RT(T.ID_LIKE)`)

**Note**: Any trait (`T()` or `RT()`) can be computed on-demand if a getter method is defined.

A trait may not have the name of an inherited attribute that is not a trait, such as the `Traitable` methods `history` and `save`. A class may not replace an inherited trait with a plain attribute or method either. Both raise `TypeError` when the class is defined:

```python
import pytest
from core_10x.traitable import Traitable, T

with pytest.raises(TypeError, match='`history`: trait name collides'):
    class Patient(Traitable):
        patient_id: str = T(T.ID)
        history: str    = T()
```

### Object Identification

All traitables have an ID and all traitables with the same ID share trait values:

- **Endogenous Traitables**: ID generated from ID traits, share values globally by ID
- **Exogenous Traitables**: ID is auto-generated UUID, share values globally by ID
- **Anonymous Traitables**: Each instance gets its own ID (e.g., instance address), cannot be persisted alone
- **Runtime Traitables**: Can be any of the above types, but never persisted (all traits are runtime)

## How Traitables Are Created

Understanding traitable creation is key to using the framework effectively:

### Creation Process

1. **ID Construction**: ID traits are evaluated to create the traitable's identity
2. **Global Lookup**: Framework searches for existing traitable with same ID in:
   - Memory cache (global cache)
   - Storage backend (if available)
3. **Instance Handling**:
   - **Always creates new instance** - construction never returns existing instance
   - **Shares trait values** with any existing instance that has the same ID
   - If no existing instance found: Creates new instance with default trait values
   - If existing instance found: Creates new instance but shares trait values from existing instance

Never override `__init__` on a traitable (doing so raises `TypeError`); put construction-time logic in `__post_init__(self)`. It runs on every construction — including one that shares an existing ID — so keep it idempotent.

### Why Storage Context is Required

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T, RT
from datetime import date

# This requires storage context because Person has regular (stored) traits
class Person(Traitable):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    dob: date = T() 

# Storage context required for non-runtime traitables
with CACHE_ONLY():  # or MongoStore.instance()
    person = Person(first_name="Alice", last_name="Smith")
    person.dob = date(1990, 5, 15)
```

### Runtime Traitables Exception

A traitable whose every trait is a runtime trait (`RT()` or a bare annotation with no stored ID traits) never needs a storage context — construction, assignment, and computation all work without one. The `Calculator` below is the canonical example.

## Your First Traitable

Let's start with a simple runtime traitable that doesn't require storage context:

```python
from core_10x.traitable import Traitable

class Calculator(Traitable):
    # Runtime traits - not stored
    x: int
    y: int
    sum: int      # Computed via sum_get()
    product: int  # Computed via product_get()

    def sum_get(self) -> int:
        """Getter method - computes sum of x and y."""
        return self.x + self.y

    def product_get(self) -> int:
        """Getter method - computes product of x and y."""
        return self.x * self.y

# Runtime traitables work without storage context
calc = Calculator(x=5, y=3)
assert calc.sum == 8        # 8
assert calc.product == 15   # 15

# Update values and see automatic recomputation
calc.x = 10
assert calc.sum == 13    # 13
```

## Getters, Setters, and Validation

`py10x-core` provides mechanisms for computed traits, validation, and data transformation:

### Getters (Computed Traits)

Any trait can be computed on-demand by defining a getter method:

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.trait import trait_value
from core_10x.traitable import Traitable, T, RT
from datetime import date

class Person(Traitable):
    first_name: str  = T(T.ID)  // 'given name'
    last_name: str   = T(T.ID)  // 'family name'
    dob: date        = T()      // 'date of birth'

    # Computed traits using getters
    full_name: str   = RT()     // 'first and last name'
    age: int         = T()      // 'full years, from dob'
    older_than: bool = RT()     // 'older than the given number of years'

    def full_name_get(self) -> str:
        """Getter method - computes full name on-demand."""
        return f"{self.first_name} {self.last_name}"

    def age_get(self) -> int:
        """Getter method - computes age from date of birth."""
        if not self.dob:
            return 0
        today = date.today()
        years = today.year - self.dob.year
        if (today.month, today.day) < (self.dob.month, self.dob.day):
            years -= 1
        return years

    def older_than_get(self, years: int) -> bool:
        """A getter with parameters: the trait is read as a call."""
        return self.age > years

# Usage
with CACHE_ONLY():
    person = Person(first_name="Alice", last_name="Smith", dob=date(1990, 5, 15), _replace=True)
    assert person.full_name == "Alice Smith"  # Computed
    assert person.age == date.today().year - 1990 - (1 if (date.today().month, date.today().day) < (5, 15) else 0)
    assert person.older_than(30) and not person.older_than(90)

    # Each argument set has its own value; set one with trait_value(value, *args)
    person.older_than = trait_value(True, 90)
    assert person.older_than(90)

assert Person.trait('dob').ui_hint.tip == 'date of birth'
assert Person.trait('dob').ui_hint.label == 'Dob'   # the label still comes from the name
```

`// 'text'` attaches a description to a trait: it is the trait's tooltip in the UI and its `tip` in [class introspection](#class-introspection). Without one, the tip is the label, which is built from the trait name.

A trait marked `T.EVAL_ONCE` runs its getter on first read and keeps that value; assigning to it afterwards raises `TypeError`:

```python
from datetime import datetime
from core_10x.traitable import Traitable, T, RT

class Session(Traitable):
    user: str         = RT(T.ID)
    started: datetime = RT(T.EVAL_ONCE)  // 'computed on first read, then frozen'

    def started_get(self) -> datetime:
        return datetime.now()

s = Session(user='alice')
assert s.started == s.started
try:
    s.started = datetime.now()
except TypeError as e:
    assert 'EVAL_ONCE' in str(e)
else:
    assert False, 'EVAL_ONCE trait must not be modified'
```

A trait marked `T.READ_ONLY` never holds a set value in the scope its object lives in: there its value always comes from its getter, or from its default. `set_value()` and `raw_set_value()` return a failed `RC`; an assignment raises, and so does a constructor that is given a value for it. A stored `T.READ_ONLY` trait is written on save, so a store can search by it, but it is not loaded back: after loading, the value still follows its getter.

A `T.READ_ONLY` trait may still have a setter. The setter is called and can set other traits, the inputs its getter reads, but it cannot store the trait itself: see [Setters Can Propagate Values to Other Traits](#setters-can-propagate-values-to-other-traits).

In a scope below the object's own, a nested `GRAPH_ON()` or a [`Scenario`](#scenario--named-scopes), the trait can be given a what-if value. It stands in front of the real value there and is gone when that scope is left. `save()` adds no check: an object saved from such a scope is written as that scope sees it.

```python
from core_10x.exec_control import GRAPH_ON
from core_10x.traitable import Traitable, T, RT

class Rectangle(Traitable):
    name: str     = RT(T.ID)
    width: float  = RT()
    height: float = RT()
    area: float   = RT(T.READ_ONLY)  // 'always computed, never set'

    def area_get(self) -> float:
        return self.width * self.height

r = Rectangle(name='r')
r.width  = 2.
r.height = 3.
assert r.area == 6.

assert not r.set_value('area', 10.)   # a failed RC, no exception
try:
    r.area = 10.
except RuntimeError as e:
    assert 'READ_ONLY' in str(e)
else:
    assert False, 'READ_ONLY trait must not be set'

r.width = 4.
assert r.area == 12.

with GRAPH_ON():        # a scope below the one r lives in
    r.area = 100.       # a what-if value
    assert r.area == 100.
assert r.area == 12.
```

To make a trait only not editable in a form, while code still sets it, give it the UI flag instead: `Ui(flags=Ui.READ_ONLY)`. A `T.READ_ONLY` trait with no setter is shown read-only in a form as well; one with a setter stays editable, since the setter takes the value.

### Setters (Validation and Transformation)

Setters provide validation and data transformation. They are automatically called on assignment:

```python
from core_10x.traitable import Traitable, RC, RC_TRUE

class Person(Traitable):
    email: str
    age: int
    
    def email_set(self, trait, value: str) -> RC:
        """Setter method - validates email format."""
        if '@' not in value or '.' not in value.split('@')[1]:
            return RC(False, f'Invalid email format: "{value}"')
        
        # Use raw_set_trait_value to bypass the setter
        return self.raw_set_trait_value(trait, value)
    
    def age_set(self, trait, value: int) -> RC:
        """Setter method - validates age range."""
        if value < 0:
            return RC(False, "Age cannot be negative")
        if value > 150:
            return RC(False, "Age cannot exceed 150")
        
        return self.raw_set_trait_value(trait, value)

# Usage with automatic validation
person = Person()

# Setters are called automatically on assignment
try:
    person.email = 'invalid-email'  # Throws exception with "Invalid email format"
except RuntimeError as e:
    assert "Invalid email format" in str(e)

person.email = 'alice@example.com'  # Valid email - succeeds
person.age = 25  # Valid age - succeeds
person['age'] = 26  # By name - same as person.age = 26, setter included
assert person['age'] == 26

# Programmatic setting: setters run in keyword order and stop at the first failure
result = person.set_values(age=30, email='bob@example.com')
assert result, f"Set failed: {result.error()}"

result = person.set_values(age=200, email='carol@example.com')
assert "Age cannot exceed 150" in result.error()
assert person.email == 'bob@example.com'  # not reached
```

### Verifiers (Validation on verify() and save())

Verifiers are validation methods that run only when `entity.verify()` is called or when the entity is saved (because `save()` calls `verify()` first). Unlike setters, they are **not** run on assignment. Use verifiers for checks that do not need to block assignment. A `*_verify` method checks one trait; put checks across traits in `post_verify(self)`, which runs only after every trait has passed its own checks. `T.NOT_EMPTY` makes a trait required without writing a verifier.

```python
from core_10x.traitable import Traitable, T, RT, RC, RC_TRUE

class Example(Traitable):
    code: str  = RT(T.NOT_EMPTY)  // 'required: verify() fails while empty'
    floor: int = RT(0)
    limit: int = RT(0)

    def code_verify(self, t, value: str) -> RC:
        """Run on verify() or save(); not on set."""
        if value and not value.isalnum():
            return RC(False, "code must be alphanumeric")
        return RC_TRUE

    def limit_verify(self, t, value: int) -> RC:
        if value is not None and value > 100:
            return RC(False, "limit must be <= 100")
        return RC_TRUE

    def post_verify(self) -> RC:
        """Cross-trait check; runs only after every trait passed its own checks."""
        if self.floor > self.limit:
            return RC(False, f"floor {self.floor} exceeds limit {self.limit}")
        return RC_TRUE

e = Example()
assert "must not be empty" in e.verify().error()  # NOT_EMPTY

# Invalid values can be set; verification fails when requested
e.code = "invalid-code"
e.limit = 150
assert e.code == "invalid-code"
assert e.limit == 150

rc = e.verify()
assert not rc  # fails due to code_verify and limit_verify

# Fix and verify
e.code = "valid"
e.limit = 50
e.floor = 60
assert "exceeds limit" in e.verify().error()  # post_verify

e.floor = 10
e.verify().throw()  # success
```

### Setters Can Propagate Values to Other Traits

```python
from core_10x.traitable import Traitable, RC, RC_TRUE

class Person(Traitable):
    first_name: str
    last_name: str
    full_name: str
    
    def full_name_set(self, trait, value: str) -> RC:
        """Setter that propagates to other traits when full name is set."""
        # Don't set full_name - let the getter compute it
        # Instead, propagate to other traits by splitting the full name
        name_parts = value.strip().split(' ', 1)  # Split on first space only
        if len(name_parts) == 2:
            self.first_name = name_parts[0]
            self.last_name = name_parts[1]
        elif len(name_parts) == 1:
            self.first_name = name_parts[0]
            self.last_name = ""
        
        return RC_TRUE
    
    def full_name_get(self) -> str:
        """Getter that computes full name from first and last names."""
        if self.first_name and self.last_name:
            return f"{self.first_name} {self.last_name}"
        elif self.first_name:
            return self.first_name
        else:
            return ""

# Usage - setting full name automatically splits into first and last
person = Person()
person.full_name = "Alice Smith"  # Automatically sets first_name="Alice" and last_name="Smith"

assert person.first_name == "Alice"  # Propagated
assert person.last_name == "Smith"   # Propagated
assert person.full_name == "Alice Smith"  # Computed from first_name + last_name

# Setting individual names and computing full name
person.first_name = "Bob"
person.last_name = "Johnson"
assert person.full_name == "Bob Johnson"  # Computed by getter

# Setting full name with single name
person.full_name = "Madonna"  # Sets first_name="Madonna", last_name=""
assert person.first_name == "Madonna"
assert person.last_name == ""
assert person.full_name == "Madonna"  # Computed by getter
```

Mark such a trait `T.READ_ONLY` and the kernel holds the setter to this: it is called and sets the inputs, while storing the trait itself is refused. The trait then always follows its getter, so what depends on it stays right. Return the `RC` of `raw_set_value()` from a setter: a setter that drops it reports success although nothing was stored.

```python
from core_10x.traitable import Traitable, T, RT, RC

class Room(Traitable):
    name: str     = RT(T.ID)
    width: float  = RT()
    length: float = RT()
    area: float   = RT(T.READ_ONLY)
    volume: float = RT(T.READ_ONLY)

    def area_get(self) -> float:
        return self.width * self.length

    def area_set(self, trait, value: float) -> RC:
        return self.set_value('width', value / self.length)  # an input is set; area itself stays computed

    def volume_get(self) -> float:
        return self.area * 2.5

    def volume_set(self, trait, value: float) -> RC:
        return self.raw_set_value(trait.name, value)         # tries to store the trait itself

room = Room(name='study')
room.length = 4.
room.area   = 12.               # the setter sets width
assert room.width == 3.

room.length = 5.
assert room.area == 15.         # still computed

assert not room.set_value('volume', 100.)   # refused: a failed RC
assert room.volume == 37.5
```

**Key Difference from Converters:**
- **Converters**: Transform the input value for the same trait
- **Setters**: Can set multiple traits in response to one assignment
- **Use Case**: Business logic that requires updating related data when one field changes


### Convert Methods

Converters are automatically called when there's a **type mismatch** between the assigned value and the trait type:

```python
from core_10x.traitable import Traitable, RC, RC_TRUE
from core_10x.exec_control import CONVERT_VALUES_ON, CONVERT_VALUES_OFF, DEBUG_ON

class Person(Traitable):
    name: bytes  # Expects bytes (runtime trait)
    status: str  # Expects string (runtime trait)
    
    def name_from_str(self, trait, value: str) -> bytes:
        """Convert from string - title case the name."""
        return value.title().encode()
    
    def name_from_any_xstr(self, trait, value) -> bytes:
        """Convert from non-string - convert to string and title case."""
        return str(value).title().encode()
    
    def status_from_any_xstr(self, trait, value) -> str:
        """Convert any value to lowercase string."""
        return str(value).lower()

# With CONVERT_VALUES_ON - converters called for type mismatches
with CONVERT_VALUES_ON():
    person = Person()
    person.name = "alice smith"  # str -> bytes (mismatch) - calls name_from_str
    person.status = True         # bool -> str (mismatch) - calls status_from_any_xstr
    
    assert person.name == b"Alice Smith"  # Converted to bytes
    assert person.status == "true"        # Converted to string

# With CONVERT_VALUES_OFF - no automatic conversion
with CONVERT_VALUES_OFF():
    person = Person()
    person.name = "alice smith"  # No conversion - stores as string
    person.status = "active"     # No conversion - stores as string
    
    assert person.name == "alice smith"  # Stored as-is
    assert person.status == "active"     # Stored as-is
```

### Convert vs Getter/Setter

- **`_from_str` methods**: Automatic conversion when setting string values
- **`_from_any_xstr` methods**: Automatic conversion when setting non-string values
- **`_get` methods**: Computation when accessing values  
- **`_set` methods**: Validation and transformation when setting values
- **Setters can propagate to other traits**: Unlike converters, setters can set multiple traits in response to one assignment
- **Under `GRAPH_ON`**: reads inside custom setters and converters are **not** tracked as upward reactive dependencies of the caller (they only decide what gets stored). Getter reads **are** tracked. See [What is (and is not) tracked as an upward dependency](#what-is-and-is-not-tracked-as-an-upward-dependency).

## Object Identification System

All traitables have an ID and share trait values globally by ID. Let's explore the different types:

### Endogenous Traitables (ID from ID Traits)

```python
from core_10x.traitable import Traitable, RT, T
from core_10x.exec_control import CACHE_ONLY

class Person(Traitable):
    # ID traits - define identity for global sharing
    first_name: str = RT(T.ID)
    last_name: str = RT(T.ID)

    # Runtime traits - not stored
    full_name: str
    initials: str

    def full_name_get(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def initials_get(self) -> str:
        return f"{self.first_name[0]}{self.last_name[0]}"

# Endogenous traitables: ID generated from ID traits
person1 = Person(first_name="Alice", last_name="Smith")
person2 = Person(first_name="Alice", last_name="Smith")  # Same ID traits = same ID

# Both instances share the same computed values (same ID)
assert person1.full_name == person2.full_name  # "Alice Smith"
assert person1.initials == person2.initials    # "AS"
assert person1 == person2  # Equal due to same ID
assert person1.id() == person2.id()  # Same ID
# Note: person1 is person2 would be False - they're different objects

assert person1.id_trait_values() == {'first_name': 'Alice', 'last_name': 'Smith'}
bob = person1.morph(first_name="Bob")  # same class, some ID traits replaced
assert bob.full_name == "Bob Smith"
```

For an ID trait with long values, add `T.HASH`: its value enters the ID as an MD5 digest.

```python
from core_10x.traitable import Traitable, T, RT

class Document(Traitable):
    kind: str = RT(T.ID)
    body: str = RT(T.ID | T.HASH)  // 'long ID part: hashed into the ID'

doc = Document(kind='memo', body='x' * 10_000)
kind, digest, _ = doc.id().value.split('|')
assert kind == 'memo' and len(digest) == 32
```

#### Setting Non-ID Traits at Construction: `_replace` and `_update`

By default, only ID and ID_LIKE traits may be provided during construction.  To also supply non-ID traits, use one of two constructor flags:

| | `_replace=True`                    | `_update=True` |
|---|------------------------------------|---|
| Non-ID traits allowed in constructor | Yes                                | Yes |
| Traits **not** provided | Cleared                            | Preserved |
| Traits provided | Set to the given value             | Set to the given value |
| Typical use | Full overwrite / initial population | Partial update of specific traits |

**Convenience class methods** wrap the flags for readability:

| Method | Equivalent |
|---|---|
| `Cls.new_or_replace(**kwargs)` | `Cls(**kwargs, _replace=True)` |
| `Cls.new_or_update(**kwargs)` | `Cls(**kwargs, _update=True)` |

**How the initialization works:**

1. ID and ID_LIKE traits are set first to compute the object's identity.
2. If an entity with that ID already exists: for `_replace`, its non-ID cached slots are cleared; for `_update`, they are left untouched.  If no entity exists, a new one is created in either case.
3. The non-ID traits provided in the call are written into the cache.  Any trait not provided has its slot cleared (`_replace`) or retains its previous value (`_update`, existing entity only).  A cleared slot is not necessarily `XNone` on the next read — a getter or a trait default will still produce a value.

**Example:**

```python
from core_10x.traitable import Traitable, T
from core_10x.exec_control import CACHE_ONLY
from core_10x.xnone import XNone

class Config(Traitable):
    name:    str = T(T.ID)
    host:    str = T()
    port:    int = T()
    timeout: int = T(10)

with CACHE_ONLY():
    # Full population with _replace — unspecified traits become XNone.
    Config.new_or_replace(name='db', host='localhost', port=5432, timeout=30)
    cfg = Config(name='db')
    assert cfg.host    == 'localhost'
    assert cfg.port    == 5432
    assert cfg.timeout == 30

    # Partial update with _update — only host changes; port and timeout are kept.
    Config.new_or_update(name='db', host='prod-server')
    assert cfg.host    == 'prod-server'
    assert cfg.port    == 5432           # preserved
    assert cfg.timeout == 30             # preserved

    # _replace again — unspecified traits are cleared.
    Config.new_or_replace(name='db', host='other-server')
    assert cfg.host    == 'other-server'
    assert cfg.port    is XNone          # cleared
    assert cfg.timeout == 10             # cleared
```

#### Unknown Trait Names

A keyword that is not a trait raises `TypeError` in the constructor, `new_or_replace`, `new_or_update`,
`existing_instance` and `set_values`, so a misspelled name doesn't go unnoticed. `morph` and `id_trait_values` also
raise on a trait that is not an ID trait. Pass `_ignore_unknown_traits=True` to skip such keywords, e.g. when they come
from a dict with other keys:

```python
import pytest
from core_10x.traitable import Traitable, T
from core_10x.exec_control import CACHE_ONLY

class Server(Traitable):
    name: str = T(T.ID)
    port: int = T()

with CACHE_ONLY():
    with pytest.raises(TypeError, match=r'Server\.prot - unknown trait'):
        Server.new_or_replace(name='db', prot=5432)

    row = {'name': 'db', 'port': 5432, 'comment': 'from a CSV'}
    server = Server.new_or_replace(**row, _ignore_unknown_traits=True)
    assert server.port == 5432

    with pytest.raises(TypeError, match=r'Server\.port - not an ID trait'):
        server.morph(port=5433)
```

#### ID_LIKE Traits

ID_LIKE traits participate in ID construction **indirectly** by affecting ID traits through getters or setters, but are not included in the ID calculation directly. A common pattern is:

```python
from core_10x.traitable import Traitable, RT, T

class Cross(Traitable):
    cross: str = RT(T.ID)         # ID trait, e.g. "GBP/USD"
    base_ccy: str = RT(T.ID_LIKE)  # helper traits
    quote_ccy: str = RT(T.ID_LIKE)

    def cross_get(self) -> str:
        return f'{self.base_ccy}/{self.quote_ccy}'
```

Here `base_ccy` and `quote_ccy` are ID_LIKE traits; changing them changes the `cross` ID trait value via the getter, and thus the logical identity, even though only `cross` is marked as `T.ID`. They can be set during initialization without requiring `_replace=True` because they are often needed to compute the actual ID traits.

A storable class may have an `RT(T.ID_LIKE)` trait, e.g. a source name from which the getter of a stored ID trait looks up the provider. It is never stored, so an object loaded from the store has no value for it unless its getter gives one, and `id_trait_values()` / `morph()` leave it out.

When identity is built under `GRAPH_ON`, reads performed only to compute that identity (ID-trait getters inside `endogenous_id`) do not attach as upward deps of the constructing caller. See [What is (and is not) tracked as an upward dependency](#what-is-and-is-not-tracked-as-an-upward-dependency).

#### NamedTraitable

For entities identified by a single name, derive from `NamedTraitable`, which already has `name: str = T(T.ID)`. The name can be passed positionally:

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import NamedTraitable, T

class Ccy(NamedTraitable):
    digits: int = T(2) // 'minor-unit digits'

with CACHE_ONLY():
    Ccy.new_or_replace(name='JPY', digits=0)
    assert Ccy('JPY').digits == 0  # positional name: an existing instance or ValueError
    assert Ccy(name='USD').digits == 2
```

### Exogenous Traitables (Auto-generated UUID)

```python
from core_10x.traitable import Traitable, T
from core_10x.exec_control import CACHE_ONLY
from datetime import datetime

class DataCaptureEvent(Traitable):
    # No ID traits - gets auto-generated UUID
    capture_time: datetime = T()
    raw_data: str = T()
    processed_data: str  # Runtime trait

    def processed_data_get(self) -> str:
        """Runtime computation - not stored in database."""
        return self.raw_data.upper().strip()

# Exogenous traitables: ID is auto-generated UUID
with CACHE_ONLY():
    event1 = DataCaptureEvent(capture_time=datetime.now(), raw_data="sensor_reading")
    event2 = DataCaptureEvent(capture_time=datetime.now(), raw_data="sensor_reading")

    assert event1.id() != event2.id()  # Different UUIDs
    assert event1 != event2  # Different instances, different IDs
```

### Anonymous Traitables (Instance-specific ID)

```python
from core_10x.traitable import Traitable, T, AnonymousTraitable
from core_10x.exec_control import CACHE_ONLY


class AnonymousData(AnonymousTraitable):
    # No ID traits - each instance gets its own ID (e.g., instance address)
    value: str = T()
    timestamp: float = T()


class DataRecord(Traitable):
    name: str = T(T.ID)
    data: AnonymousData = T(T.EMBEDDED)  # Embedded anonymous traitable


# Anonymous traitables: each instance gets its own ID
with CACHE_ONLY():
    record = DataRecord(name="sensor_001", data=AnonymousData(value="temp: 72.5", timestamp=1234567890.0), _replace=True)
    assert record.data.id() is not None  # Instance-specific ID
```

### Runtime Traitables (Only runtime traits, Never Persisted)

```python
from core_10x.traitable import Traitable

class Calculator(Traitable):
    # Only runtime traits - can be any identification type
    x: int
    y: int
    sum: int
    product: int

    def sum_get(self) -> int:
        return self.x + self.y

    def product_get(self) -> int:
        return self.x * self.y

# Runtime traitables: never persisted, all traits are runtime
calc = Calculator(x=5, y=3)
assert calc.id() is not None  # Has ID but never persisted
```

`Cls.runtime()` makes a runtime subclass of a storable class — the same traits, all `RUNTIME` — for what-if work that must never touch a store:

```python
from core_10x.traitable import Traitable, T

class Trade(Traitable):
    trade_id: str = T(T.ID)
    notional: float = T()

WhatIfTrade = Trade.runtime()
t = WhatIfTrade(trade_id='T1')  # no storage context needed
t.notional = 1e6
assert not WhatIfTrade.is_storable() and isinstance(t, Trade)
```

## Storage and Regular Traits

Now let's introduce storage and regular (stored) traits:

### Regular Traits with Storage Context

```python
from core_10x.traitable import Traitable, T, RC, RC_TRUE
from core_10x.exec_control import CACHE_ONLY
from datetime import date

class Person(Traitable):
    # ID traits - define identity for global sharing
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    
    # Regular traits - stored and searchable
    dob: date = T()
    weight_lbs: float = T(fmt=',.1f')  // 'weight in pounds'
    
    # Runtime traits - not stored
    age: int
    full_name: str

    def age_get(self) -> int:
        """Getter method - computes age from date of birth."""
        if not self.dob:
            return 0
        today = date.today()
        return today.year - self.dob.year

    def full_name_get(self) -> str:
        """Getter method - combines first and last name."""
        return f"{self.first_name} {self.last_name}"
    
    def age_set(self, trait, value: int) -> RC:
        """Setter method - validates age and updates date of birth."""
        if value < 0:
            return RC(False, "Age cannot be negative")
        if value > 150:
            return RC(False, "Age cannot exceed 150")
        
        # Calculate date of birth from age
        today = date.today()
        birth_year = today.year - value
        dob = self.dob
        self.dob = date(birth_year, dob.month, dob.day)
        return RC_TRUE

    def weight_lbs_to_str(self, trait, value) -> str:
        """Display text; trait.to_str applies fmt."""
        return f'{trait.to_str(value)} lbs'

# Regular traits require storage context
with CACHE_ONLY():  # No traitable store, in-memory caching only
    person = Person(first_name="Alice", last_name="Smith")
    person.dob = date(1990, 5, 15)
    person.weight_lbs = 130.0
    assert person.value_to_str(Person.trait('weight_lbs')) == '130.0 lbs'

    # Access computed traits
    assert person.age == date.today().year - 1990  # Computed from dob
    assert person.full_name == "Alice Smith"        # Computed from first_name + last_name

    # Use setter with validation
    person.age = 25  # Updates dob automatically
    assert person.dob == date(date.today().year - 25, 5, 15)  # Updated DOB
```

`fmt` is a Python format spec applied when a value is shown as text (in the UI, or by `value_to_str`); a `*_to_str` method replaces that text altogether.

### Traitable Store and persistence

The framework uses a **Traitable Store** for persistence. Backends in `infra_10x` include:

- **MongoDB** — `MongoStore` (`mongodb://…`)
- **PostgreSQL** — `PostgresStore` (`postgresql://…`, ibis-backed)
- **DuckDB** — `DuckDbStore` (`duckdb://…`; in-process / in-memory, used heavily by `core_10x` tests)

Local MongoDB and PostgreSQL setup: [INSTALLATION.md](INSTALLATION.md#optional-database-dependencies). Example with the MongoDB backend (PostgreSQL is the same pattern via URI — see [Connecting to stores](#connecting-to-stores)):

```python
from datetime import date
from infra_10x.mongodb_store import MongoStore
from core_10x.code_samples.person import Person

# Connect to a Traitable Store (MongoDB backend)
traitable_store = MongoStore.instance(
    hostname="localhost",
    dbname="myapp", 
)

# Use traitable store context for persistence
with traitable_store:
    person = Person(first_name="Alice", last_name="Smith")
    person.dob = date(1990, 5, 15)
    person.save()  # Persists to traitable store backed by Mongo
```
A store context (`with store:`) is low level; applications should connect to stores through [resources](#namedresource-and-class-associations).

By default `save()` also persists **new** storable references (`_rev == 0`) via `BSaveRefs.NEW_ONLY`. For a full graph save use `person.save(save_references=BSaveRefs.ALL)` (or `True`); for the root only, `BSaveRefs.NONE` (or `False`).

### Connecting to stores

You can connect to a store in three ways:

1. **Direct instance:** `MongoStore.instance(hostname='localhost', dbname='myapp')` (or `PostgresStore.instance(...)` / `DuckDbStore.instance(...)`)
2. **URI:** `TsStore.instance_from_uri(...)` (from `core_10x.ts_store`) — e.g. `mongodb://localhost/myapp`, `postgresql://localhost:5432/postgres`, `duckdb://localhost/scratch`
3. **Environment variable:** Set `XX_MAIN_TS_STORE_URI` to define a default global store used by all storable traitables — see [Configuration](#configuration) for the full list of supported environment variables.

For per-class store routing, transactions, `TsUnion`, and the full persistence API see **[Traitable Store](#traitable-store)**.  
For relational databases (ibis-backed queries and ADBC bulk inserts), see **[Relational Database (RelDb)](#relational-database-reldb)**.

### Traitable Store Union (TsUnion)

TsUnion allows you to combine multiple storage backends for unified access:

```python
from datetime import date    

from core_10x.code_samples.person import Person
from core_10x.trait_filter import f
from core_10x.traitable import Traitable, T
from core_10x.ts_union import TsUnion
from infra_10x.mongodb_store import MongoStore

# Create multiple stores
dev_store = MongoStore.instance(hostname="localhost", dbname="my_dev_data")
prod_store = MongoStore.instance(hostname="localhost", dbname="my_prod_data")

# Create a union of stores
ts_union = TsUnion(dev_store, prod_store)

# Use the union for unified access
with ts_union:
    
    # Usage with TsUnion
    person = Person(first_name="Alice", last_name="Smith")
    person.dob = date(1990, 5, 15)
    person.save()  # Persists to the first store in the union

    # Search across all stores
    assert Person.load_many(f(first_name="Alice"))[0].first_name=='Alice'

with dev_store:
    assert Person.load_many(f(first_name="Alice"))[0].first_name=='Alice'

with prod_store:
    assert not Person.load_many(f(first_name="Alice"))

```

### How TsUnion Works

TsUnion provides a unified interface to multiple storage backends with a hierarchical approach:

1. **Write Operations**: Saves to the **first store** in the union (head store)
2. **Read Operations**: 
   - **Load**: Searches stores in order, returns first match found
   - **Find/Search**: Merges results from ALL stores, sorted by order
3. **Delete Operations**: Deletes from head store, but only succeeds if object doesn't exist in other stores
4. **Collection Operations**: Combines collection names from all stores
5. **Aggregation**: Min/max operations work across all stores

**Key Behavior**:
- The **first store** is the primary (head) - all writes go there
- **Other stores** are read-only for the union (tail stores)
- **Search results** are merged and sorted from all stores
- **Load operations** return the first match found in any store

This is particularly useful for:
- **Read scaling** across multiple data sources
- **Data migration** with fallback to multiple stores
- **Unified access** to distributed data
- **Backup integration** where primary store is backed by read-only stores

## Traitable Type Traits

Traitables can reference other traitables through type traits:

### Reference Traits (Stored by Reference)

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Company(Traitable):
    name: str = T(T.ID)
    founded_year: int = T()

class Employee(Traitable):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    company: Company = T({'name': 'Acme Corp'})  # Reference to another traitable; default: Company(**dict), or T('Acme Corp') for the existing one by ID

# Create company and employee
with CACHE_ONLY():
    company = Company(name="Acme Corp", founded_year=2020, _replace=True)
    employee = Employee(first_name="Alice", last_name="Smith", company=company, _replace=True)
    
    # The company is stored by reference
    assert employee.serialize_object()['company'] == 'Acme Corp'

    assert Employee(first_name="Bob", last_name="Jones").company == company  # the default
```

### Embedded Traits (Stored Embedded)

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T, AnonymousTraitable


class Address(AnonymousTraitable):
    street: str = T()
    city: str = T()
    zip_code: str = T()


class Person(Traitable):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    address: Address = T(T.EMBEDDED)  # Embedded traitable


# Create person with embedded address
with CACHE_ONLY():
    person = Person(
        first_name="Alice",
        last_name="Smith",
        address=Address(street="123 Main St", city="Anytown", zip_code="12345"),
        _replace=True
    )
    
    # The address is stored embedded within the person
    assert person.serialize_object()['address'] == {'street': '123 Main St', 'city': 'Anytown', 'zip_code': '12345'}
```

**One holder.** An embedded object is stored in one place. Setting it on a stored trait of a second object raises `ValueError`; to move it, release it first (`first.address = XNone`). Inside a `list`, `set`, `dict` or `tuple` the rule is checked when the holder is serialized or saved: the same embedded object twice in one holder, or in two holders, raises there. Taking it out of a container is the release. A runtime trait may refer to an embedded object freely.

### Forward References to Sibling Traitable Classes

When two `Traitable` classes reference each other — or when a class is defined after the one that references it — you can use a **bare string annotation** to defer resolution until the referenced class has been registered:

```python
from core_10x.traitable import Traitable, T

class Order(Traitable):
    order_id: str      = T(T.ID)
    customer: Customer = T()   # Customer is defined below

class Customer(Traitable):
    name: str           = T(T.ID)
    primary_order: Order = T() # mutual reference is fine too
```

`py10x-core` resolves bare string annotations (simple identifiers only) lazily: as each `Traitable` class is registered, any pending forward references that match its name are patched automatically. No manual `update_forward_refs()` call is needed.

A trait that refers to its own class is annotated `Self`. Every trait needs an annotation (a bare `x = T()` raises `TypeError`), so use `Any` for a trait that takes any value:

```python
from typing import Any, Self
from core_10x.traitable import Traitable, T, RT

class Node(Traitable):
    name: str    = RT(T.ID)
    parent: Self = RT()  // 'a Node, too'
    payload: Any = RT()

child = Node(name='child')
child.parent = Node(name='root')
child.payload = {'k': [1, 2]}
assert child.parent.name == 'root'
```

If a bare name never resolves (missing import such as `date`, or a sibling Traitable that is never defined), the trait keeps an internal placeholder type. **Using** that trait — assignment, conversion, or constructing the placeholder — raises a clear error such as `` `xxfin.md_basis.date` is not defined `` rather than a misleading type-mismatch against the placeholder.

**Limitations**:

- Only **bare identifiers** (`Peer`) can be deferred. Composite forms such as `list[Peer]`, `Optional[Peer]`, and similar must resolve immediately — define the referenced class earlier, or use `typing.TYPE_CHECKING` to guard a non-string annotation.
- Forward references across **different packages** work if the target class is imported and registered before the referencing module is fully evaluated; if uncertain, put the import at the top of the file rather than relying on deferred resolution.

## Execution Modes and Control

`py10x-core` provides fine-grained control over computation and execution through execution modes. Each mode has specific overhead and benefits that should be considered based on your use case.

### Graph Execution Modes

#### GRAPH_ON - Dependency Tracking and Caching

**What it does**: Enables caching of automatic computations and tracks dependencies between traits.
- **Overhead**: Maintains dependency graph in memory, tracks trait relationships, triggers recomputation when dependencies change
- **Benefits**: Cached trait computation when accessed, dependency tracking ensures consistency, efficient for complex trait relationships
- **When to use**: When recomputation is more expensive than maintaining the dependency graph, or when you have complex trait relationships

**GRAPH_OFF**: The opposite of GRAPH_ON - disables dependency tracking and caching for fresh computation on every access.

```python
from core_10x.traitable import Traitable
from core_10x.exec_control import GRAPH_ON, GRAPH_OFF

class Calculator(Traitable):
    x: int
    y: int
    sum: int
    
    def sum_get(self) -> int:
        return self.x + self.y

# With dependency tracking and caching
with GRAPH_ON():
    calc = Calculator(x=5, y=3)
    assert calc.sum == 8  # Computed and cached
    assert calc.sum == 8  # From cache
    calc.x = 6
    assert calc.sum == 9  # Getter called again due to dependency change

# Without dependency tracking, fresh computation every time
with GRAPH_OFF():
    calc = Calculator(x=5, y=3)
    assert calc.sum == 8  # Getter called
    assert calc.sum == 8  # Getter called again (no caching)
    calc.x = 6
    assert calc.sum == 9  # Getter called again (no caching)
```

#### What is (and is not) tracked as an upward dependency

Under `GRAPH_ON`, a getter that reads trait `B` while evaluating trait `A`
registers `A` as depending on `B`: later changes to `B` invalidate `A`.

Some reads are **plumbing used only to decide what to store or how to identify
an object**. Those reads must not become live upward deps of the evaluating
parent (doing so can re-enter a still-running getter when the plumbing node is
later written — `set/invalidate during get`).

The kernel automatically cuts upward deps for:

| Situation | What is not tracked upward |
|---|---|
| Custom **setter** (`*_set`) | Traits read while the setter decides the stored value |
| Custom **converter** (`*_from_str` / `*_from_any_xstr`) | Traits read while converting the incoming value |
| **Identity construction** (`endogenous_id`) | ID-trait gets (including ID-trait getters) used only to compute identity at construct / `share` time |
| **`get_revision()`** | Always off-graph; `_rev` is storage metadata |

Rationale: the caller's dependency should terminate on the **value that was
stored** (or the object identity that was established), not on internal reads
used along the way. Setters and converters are never reactively re-run when
those internal inputs change, so tracking them as upward edges has no valid
invalidation semantics.

**Still tracked** (do not suppress these):

* Normal **getter** reads that feed a computed trait.
* Reads of an ID trait *after* construction, when you access it as a live
  trait value (e.g. `obj.cross` later under a parent getter). That is ordinary
  on-graph evaluation of that node — not the identity-construction cut above.

For rare cases outside the automatic cuts, use an explicit scope:

```python
from core_10x.exec_control import GRAPH_ON, UPWARD_DEPS_OFF

with GRAPH_ON():
    with UPWARD_DEPS_OFF():
        # Gets here do not attach the outer evaluating getter as a dependent.
        ...
```

`UPWARD_DEPS_OFF` stays on-graph (caching still applies) but inserts a
throwaway parent so upward edges stop there. Prefer the automatic kernel cuts
when they already cover the path; reach for the explicit scope only for
application-level plumbing that is not a setter, converter, or identity build.

To take one trait out of tracking everywhere, mark it `T.NOT_A_DEPENDENCY`:
getters may read it, but changing it never invalidates them.

```python
from core_10x.exec_control import GRAPH_ON
from core_10x.traitable import Traitable, T, RT

class Quote(Traitable):
    price: float = RT(100.0)
    seq: int     = RT(0, T.NOT_A_DEPENDENCY)  // 'bookkeeping: read, but never invalidates readers'
    label: str   = RT()

    def label_get(self) -> str:
        return f'#{self.seq}: {self.price}'

with GRAPH_ON():
    q = Quote()
    assert q.label == '#0: 100.0'
    q.seq = 1
    assert q.label == '#0: 100.0'  # seq is not a dependency: label stays cached
    q.price = 101.0
    assert q.label == '#1: 101.0'
```

See unit tests in `core_10x/unit_tests/test_graph_upward_deps.py` for the
contracts above (GraphDeps + recompute checks, plus a Ccy/CcyCross-shaped
nested-construct case).

#### GraphDeps — Querying the Dependency Graph

`GraphDeps` lets you **introspect the dependency graph** at runtime: given a particular computed trait on one object, it tells you which instances of a target class (and which of their traits) feed into that computation.  It is also the low-level entry point for **in-place perturbation** of cached node values, which is the building block of sensitivity / risk calculations.

> **Requires `GRAPH_ON`.**  The graph must be active (and the relevant computed trait must have been evaluated at least once) for `find_dependencies` to return any results.

##### Construction

```python
from core_10x.exec_control import GRAPH_ON, GraphDeps
from core_10x.traitable import Traitable
from core_10x.trait_definition import RT, T


class Source(Traitable):
    name:  str   = RT(T.ID)
    price: float = RT()


class Aggregator(Traitable):
    name:  str   = RT(T.ID)
    total: float = RT()

    def total_get(self) -> float:
        return Source(name='a').price + Source(name='b').price


with GRAPH_ON() as gp:
    Source(name='a').price = 10.0
    Source(name='b').price = 20.0
    aggregator = Aggregator(name='main')
    _ = aggregator.total             # prime: build the dependency graph
    gd = GraphDeps(
        gp,                          # the active BTraitableProcessor
        aggregator.T.total,          # BoundTrait – the "root" node (obj + trait)
        {Source: ('price',)},        # inputs_spec: target class -> traits to collect on it
    )
    assert sum(1 for _ in gd.deps()) == 2
```

`aggregator.T.total` uses the **instance-level** `.T` accessor, which returns a `BoundTrait`.  For the full breakdown of instance vs. class `.T` accessor forms see the [ClassTrait](#classtrait--trait-as-a-named-callable) section.

**Trait names are per class**: each key of `inputs_spec` maps to a tuple of trait names on that class.  An empty tuple — or an empty spec — is valid but always returns empty results (the C++ layer short-circuits immediately).  In practice, domain-specific subclasses of `GraphDeps` supply the spec so callers never need to repeat it (see [Subclassing GraphDeps](#subclassing-graphdeps--domain-specific-wrappers) below).

**Each key accepts any ancestor**: the filter is an `issubclass` check, so a key can be a shared base class that matches all its subtypes at once — without listing each concrete class explicitly.  If your domain has a common base (e.g. `Quotable`) use that; `Traitable` itself is the extreme case that matches everything.  Several keys in one spec cover the case where different families of inputs carry different traits.

```python
from core_10x.exec_control import GRAPH_ON, GraphDeps
from core_10x.traitable import Traitable
from core_10x.trait_definition import RT, T


class Quotable(Traitable):
    name:  str   = RT(T.ID)
    quote: float = RT()


class Stock(Quotable):
    pass


class Bond(Quotable):
    pass


class Portfolio(Traitable):
    name:  str   = RT(T.ID)
    value: float = RT()

    def value_get(self) -> float:
        return Stock(name='AAPL').quote + Bond(name='US10Y').quote


with GRAPH_ON() as gp2:
    Stock(name='AAPL').quote = 100.0
    Bond(name='US10Y').quote = 50.0
    portfolio = Portfolio(name='p')
    _ = portfolio.value

    # Instead of one key per concrete class, one base-class key covers all subclasses:
    gd = GraphDeps(gp2, portfolio.T.value, {Quotable: ('quote',)})
    results = [(cls.__name__, obj.name, val) for cls, obj, trait, val in gd.deps()]
    assert len(results) == 2
```

##### `deps()` — iterating discovered dependencies

`gd.deps(objects=True, trait_names=False)` yields `(cls, obj_or_id, trait_or_name, cached_value)` for every discovered dependency:

| Parameter | `True` (default) | `False` |
|-----------|-----------------|---------|
| `objects` | `obj` is a `Traitable` instance | `obj` is a raw `ID` |
| `trait_names` | `trait` is the `Trait` object | `trait` is the trait name string |

##### `perturb()` — writing back into the graph cache

`deps()` has two modes controlled by the `objects` flag:

| mode | call | yields | what to do with it |
|------|------|--------|--------------------|
| optimized | `deps(objects=False)` | raw `ID` + `Trait` object | `gd.perturb(cls, obj_id, trait, new_value)` |
| simplified | `deps(objects=True)` | `Traitable` instance + `Trait` object | `obj.set_trait_value(trait, new_value)` |
| simplified (string keys) | `deps(objects=True, trait_names=True)` | `Traitable` instance + name `str` | `obj.set_value(name, new_value)` |

The default is `objects=True, trait_names=False`.

`perturb` is designed for the optimized path: it writes directly into the graph cache using the raw `(cls, id, trait)` triple that `deps(objects=False)` returns — no Python instance is ever constructed.  It bypasses any custom `*_set` method, equivalent to `raw_set_value`.  The root computed trait is then invalidated so it recomputes on next access.

When you use `deps(objects=True)` and already hold a Traitable instance, call `set_value` / `set_trait_value` / `raw_set_value` directly on the instance — or simply assign `obj.trait = value`.

```python
from core_10x.exec_control import GRAPH_ON, GraphDeps
from core_10x.traitable import Traitable
from core_10x.trait_definition import RT, T


class Equity(Traitable):
    ticker: str   = RT(T.ID)
    price:  float = RT()


class Index(Traitable):
    name:  str   = RT(T.ID)
    value: float = RT()

    def value_get(self) -> float:
        return Equity(ticker='X').price + Equity(ticker='Y').price


# optimized: no Python instances constructed for the leaf nodes
with GRAPH_ON() as gp:
    Equity(ticker='X').price = 50.0
    Equity(ticker='Y').price = 50.0
    idx = Index(name='idx')
    _ = idx.value
    gd = GraphDeps(gp, idx.T.value, {Equity: ('price',)})

    for cls, obj_id, trait, val in gd.deps(objects=False):
        gd.perturb(cls, obj_id, trait, val * 2.0)   # cls/obj_id/trait straight from deps()

    assert idx.value == 200.0

# simplified: instances already available; set_value/assignment works directly
with GRAPH_ON() as gp:
    Equity(ticker='X').price = 50.0
    Equity(ticker='Y').price = 50.0
    idx = Index(name='idx2')
    _ = idx.value
    gd = GraphDeps(gp, idx.T.value, {Equity: ('price',)})

    for cls, obj, trait_name, val in gd.deps(trait_names=True):
        obj.set_value(trait_name, val * 2.0)

    assert idx.value == 200.0
```

##### When `deps()` returns nothing

- **Not in graph mode** (`GRAPH_OFF`): `find_dependencies` always returns an empty dict outside of graph mode.
- **Trait not yet computed**: the dependency graph node for the root trait does not exist until the trait is evaluated at least once under `GRAPH_ON`.
- **Empty spec**: an empty `inputs_spec`, or a class mapped to an empty tuple, is valid but the C++ layer short-circuits and returns nothing immediately.
- **Wrong class or trait name**: the C++ layer silently skips classes that are not subclasses of any key, and trait names that don't exist on the matched class.

##### Subclassing `GraphDeps` — domain-specific wrappers

In a larger system, define a **common base class** for all Traitable classes (current and future) that are leaf inputs for a given use case.  Using that base class as the `inputs_spec` key means new subclasses are automatically included without changing any call site — and `Traitable` itself is the extreme case that matches everything.  The idiomatic place to record which traits matter is a class-level `s_leaf_trait_names` tuple on that base class itself — right next to the trait definitions, where it stays in sync naturally.

Then create a **`GraphDeps` subclass** to encapsulate that specific use case — it reads `s_leaf_trait_names` from the base class in its constructor, so call sites supply neither the target class nor the trait list:



```python
from core_10x.exec_control import GRAPH_ON, GraphDeps
from core_10x.traitable import Traitable
from core_10x.trait_definition import RT, T


class Quotable(Traitable):
    name:  str   = RT(T.ID)
    quote: float = RT()
    s_leaf_trait_names = ('quote',)   # traits that carry market prices


class Instrument(Traitable):
    name:  str   = RT(T.ID)
    price: float = RT()

    def price_get(self) -> float:
        return Quotable(name='q1').quote + Quotable(name='q2').quote


class DomainDeps(GraphDeps):
    def __init__(self, graph, bound_trait, inputs_spec=None,
                 target_class=Quotable):
        if not inputs_spec:
            inputs_spec = {target_class: target_class.s_leaf_trait_names}
        super().__init__(graph, bound_trait, inputs_spec)


# Callers write just: the inputs spec is inferred
with GRAPH_ON() as graph:
    Quotable(name='q1').quote = 10.0
    Quotable(name='q2').quote = 20.0
    instrument = Instrument(name='inst')
    _ = instrument.price                          # prime the graph
    deps = DomainDeps(graph, instrument.T.price)  # inputs_spec inferred
    for cls, obj_id, trait, val in deps.deps(objects=False):
        deps.perturb(cls, obj_id, trait, val * 0.99)
    assert round(instrument.price, 2) == 29.70
```

#### INTERACTIVE - Required for UI Usage

**What it does**: Enables dependency tracking with caching and allows UI elements to attach to the dependency graph for automatic updates.
- **Overhead**: Maintains dependency graph in memory, tracks UI element connections, triggers UI updates when dependencies change
- **Benefits**: Cached trait computation with automatic UI updates when data changes, seamless integration with user interface elements, real-time synchronization between data and UI
- **When to use**: **Required for all UI usage** - enables UI elements to automatically update when underlying data changes

```python
from core_10x.traitable import Traitable
from core_10x.exec_control import INTERACTIVE

class Calculator(Traitable):
    x: int
    y: int
    sum: int
    
    def sum_get(self) -> int:
        return self.x + self.y

with INTERACTIVE():
    calc = Calculator(x=5, y=3)
    calc.bui_class().create_ui_node(calc, calc.T.sum, lambda: print('callback called'))
    assert calc.sum == 8  # Computed and cached
    calc.x = 10  # UI elements automatically update via callbacks
    assert calc.sum == 13  # Updated automatically
```

### Conversion Modes

#### CONVERT_VALUES_ON - Automatic Type Conversion

**What it does**: Enables automatic conversion between data types when setting trait values.
- **Overhead**: Type checking and conversion on each assignment, potential performance impact with frequent assignments, memory overhead for conversion logic
- **Benefits**: Flexible data input from various sources, automatic handling of string-to-type conversions, reduces data preparation overhead
- **When to use**: When your data sources provide different types (e.g., CSV files with string numbers, JSON with mixed types, user input), or when you need flexible data ingestion

**CONVERT_VALUES_OFF**: The opposite of CONVERT_VALUES_ON - disables automatic conversion, requiring exact type matches.

```python
from core_10x.traitable import Traitable
from core_10x.exec_control import CONVERT_VALUES_ON, CONVERT_VALUES_OFF
from core_10x.trait_method_error import TraitMethodError

class Calculator(Traitable):
    x: int
    y: int
    sum: int
    
    def sum_get(self) -> int:
        return self.x + self.y

# With automatic type conversion
with CONVERT_VALUES_ON():
    calc = Calculator()
    calc.x = "5"        # String converted to int
    calc.y = "3"        # String converted to int
    assert calc.sum == 8
    assert calc.x == 5
    assert calc.y == 3

# With strict type checking
with CONVERT_VALUES_OFF():
    calc = Calculator()
    calc.x = "5"       # No conversion occur
    calc.y = "3"       # No conversion occur
    assert calc.sum == "53" # sString concatenation in place of addition!
    assert calc.x == "5"
    assert calc.y == "3"
    

```

### Debug Modes

#### DEBUG_ON - Runtime Type Checking

**What it does**: Enables comprehensive runtime type checking, validation, and detailed error reporting.
- **Overhead**: Runtime type checking on every operation, detailed error tracking and reporting, performance impact on trait access and assignment
- **Benefits**: Comprehensive error detection, detailed error messages with context, runtime validation of trait constraints, development and debugging support
- **When to use**: During development, testing, or when debugging complex trait relationships and data validation issues
- **References**: Loading an object also loads the objects it references that are not loaded yet, directly or indirectly, so one missing from the store raises at once rather than on first access. Objects already loaded stay as they are, with any values set but not saved. Only references made while debug mode is on load this way: one made before it was turned on still loads only when read, and so does one made in debug mode once it is off

**DEBUG_OFF**: The opposite of DEBUG_ON - disables debug features for maximum performance.

```python
from core_10x.exec_control import DEBUG_ON, DEBUG_OFF
from core_10x.traitable import Traitable
from core_10x.trait_method_error import TraitMethodError

class Calculator(Traitable):
    x: int
    y: int
    sum: int
    
    def sum_get(self) -> int:
        return self.x + self.y

# With runtime type checks for debugging
calc = Calculator()

with DEBUG_ON():
    try:
        calc.x = "five"  # Detailed type error
    except TypeError as e:
        print('===',str(e))
        assert str(e) == "Calculator.x (<class 'int'>) - invalid value 'five'"  # Comprehensive error information

    
# Production mode
with DEBUG_OFF():
    calc.x = "five" # No checking
    calc.y = 3
    try:
        calc.sum # Error in the getter due to type mismatch
    except TraitMethodError as e:
        assert (
            str(e)
            == f"""Failed in <class '__doc_test_GETTING_STARTED__.Calculator'>.sum.sum_get
    object = {calc.id_value()};
original exception = TypeError: can only concatenate str (not "int") to str"""
        )
```

```python
from core_10x.exec_control import DEBUG_ON
from core_10x.traitable import T, Traitable
from core_10x.traitable_id import ID
from infra_10x.duckdb_store import DuckDbStore

class Author(Traitable, keep_history=False):
    name: str = T(T.ID)
    city: str = T()

class Book(Traitable, keep_history=False):
    title: str      = T(T.ID)
    author: Author  = T()

with DuckDbStore():
    with DEBUG_ON():
        author = Author(name="Jane", city="Bath", _replace=True)
        author.save().throw()
        Book(title="Emma", author=author, _replace=True).save().throw()

        author.city = "London"  # Not saved
        Book.load(ID("Emma"))   # Its author is already loaded
        assert author.city == "London"
```


### Storage Context Modes

#### `CACHE_ONLY` - In-Memory Operations

**What it does**: Provides in-memory caching without persistent storage.

**Use case**: Testing, temporary computations, or when persistence is not needed.

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Person(Traitable):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    full_name: str
    
    def full_name_get(self) -> str:
        return f"{self.first_name} {self.last_name}"

with CACHE_ONLY():
    person = Person(first_name="Alice", last_name="Smith")
    # Operations work in memory only
    assert person.full_name == "Alice Smith"  # Computed and cached in memory
```

`CACHE_ONLY` is low level, meant for tests and scripts; applications should connect to stores through [resources](#namedresource-and-class-associations).

### Scenario — Named Scopes

A `Scenario` is a scope in which trait values (both set and computed) are cached and isolated from other scenarios.  Computed traits are dependency-tracked within the scope.  Scenarios can be named or anonymous:

- **Named** `Scenario('name')` is a singleton — re-entering the same name from anywhere in the codebase resumes the same scope with all previously cached values intact.
- **Anonymous** `Scenario()` creates a fresh scope each time; the scope is discarded on exit and a new empty one is created on re-entry.
- **Nested** scenarios inherit set values from their parent as a starting point and then diverge independently.

```python
from core_10x.scenario import Scenario
from core_10x.traitable import Traitable, RT, T

class Instrument(Traitable):
    ticker:     str   = RT(T.ID)
    price:      float = RT()
    fair_value: float = RT()

    def fair_value_get(self) -> float:
        return self.price * 1.05

msft = Instrument(ticker='MSFT')

# Named scenario — scope is preserved across exits, re-enterable by name.
with Scenario('base'):
    msft.price = 100.0
    msft.fair_value             # computed and cached → 105.0

    # Nested scenario inherits price = 100 from 'base', then diverges.
    with Scenario('stressed'):
        msft.price = 80.0       # override in 'stressed' only
        msft.fair_value         # recomputed → 84.0

# Re-enter 'base' from anywhere — scope and cache are intact.
with Scenario('base'):
    msft.price                  # still 100.0
    msft.fair_value             # still 105.0 (cached)

# Anonymous scenario — fresh scope each time, discarded on exit.
with Scenario():
    msft.price = 50.0           # isolated; 'base' scope unaffected
# scope gone; next Scenario() would start fresh again
```

#### Taking results out of a Scenario

A `ScenarioResult` is how an app takes values out of a `Scenario`: create it outside, fill it inside.

```python
from core_10x.scenario import Scenario, ScenarioResult
from core_10x.traitable import Traitable, RT, T

class Instrument(Traitable):
    ticker:     str   = RT(T.ID)
    price:      float = RT()
    fair_value: float = RT()

    def fair_value_get(self) -> float:
        return self.price * 1.05

class BumpReport(ScenarioResult):
    name:   str  = RT(T.ID)
    values: dict = RT()

msft = Instrument(ticker = 'MSFT')

report = BumpReport(name = 'msft')
report.values = {}

with Scenario():
    msft.price = 80.0                               # what-if: stays inside
    report.values['stressed'] = msft.fair_value     # result: there after the exit

report.values                                       # {'stressed': 84.0}
```

Inside a Scenario, a `ScenarioResult` created outside is read and written in its own scope, not in the Scenario's. There is one copy of it, so setting a trait and changing a `list` or `dict` in place both work, and what was collected before an exception stays collected. A getter of a `ScenarioResult` should read only its own traits. A `ScenarioResult` created inside a Scenario lives and ends with it.

Inside a Scenario only a `ScenarioResult` may be saved. `save()` of any other object returns a failed `RC`, so a what-if value cannot reach the store.

### Global Objects — Reference Data for Every Scope and Thread

An object belongs to the scope it was first made in, and can't be used after that scope ends. For reference data such as a currency or a calendar, which is the same everywhere, mark the class `global_cache = True`: its objects are made and loaded on the **global cache**, which is above every scope of every thread.

```python
from core_10x.exec_control import GRAPH_ON
from core_10x.traitable import Traitable, RT, T

class Currency(Traitable, global_cache=True):
    code:   str = RT(T.ID)
    digits: int = RT()

with GRAPH_ON():
    usd = Currency(code='USD', digits=2, _replace=True)   # made inside a graph, on the global cache
    usd.digits = 4                                        # set later: in the graph only

assert usd.digits == 2                                    # usable after the graph, with what it was made with
```

- What an object is created or loaded with is on the global cache, for every thread. What is set or computed afterwards is in the scope that did it, as for any object: off-graph, that is the default cache of the current thread.
- No scope is the global cache, so such an object is always used below its own scope, off-graph as in a graph: `is_set()` tells what was set in the current scope, not what the object was made or loaded with, and `evict_from_cache()` is refused.
- An object is loaded from the store once per process, by the first thread that needs it; the others wait for it. So a class is global only if all the threads use one store for it, and if nobody minds that its objects stay in memory.
- A subclass of a global class is global.
- What a global object refers to in the store is loaded with it, on the global cache, whatever its class. A value given to it at creation, or set on it later, must not be an object of a graph or a scenario: reading it after that scope ends raises `origin cache is not reachable`.
- `BTP.create_root()`, and so `AsOfContext`, has a global cache of its own: inside it a global object is made or loaded anew, and ends with it.

### Scopes in Threads, Generators and Async Code

Execution-control blocks (`GRAPH_ON`, `GRAPH_OFF`, `DEBUG_ON`, `CONVERT_VALUES_ON`, `INTERACTIVE`, …) and `Scenario` are scopes on a stack that belongs to the current **thread**. A new thread starts with a default processor and a default cache of its own, without the scopes of the thread that started it. An object made in another thread can't be used there: it raises `origin cache is not reachable`. An object of a [global class](#global-objects--reference-data-for-every-scope-and-thread) can.

To work in one graph from several threads, create its processor with `share` and enter it in the other threads with `BTP.get_shared()`:

```python
import threading

from core_10x.exec_control import BTP, GRAPH_ON
from core_10x.trait_definition import RT, T
from core_10x.traitable import Traitable

class Position(Traitable):
    ticker: str     = RT(T.ID)
    qty: int        = RT(100)
    value: float    = RT()

    def value_get(self) -> float:
        return self.qty * 2.5

with GRAPH_ON(share = 'positions'):
    ibm = Position(ticker = 'IBM')
    assert ibm.value == 250.0

seen = []

def worker():
    with BTP.get_shared('positions'):
        seen.append(ibm.value)      # computed in the main thread: read from the shared graph

thread = threading.Thread(target = worker)
thread.start()
thread.join()
assert seen == [250.0]

BTP.unshare('positions')        # frees the name: a thread that already got the processor keeps it
```

- Every execution-control function that creates a processor takes `share`; `BTP.current().share(name)` shares the current one. Sharing a processor again under its name does nothing; a name held by another processor raises `BtpSharingError`, a `ValueError`.
- `BTP.unshare(name)` frees the name: threads that already got the processor keep using it, and a new `get_shared(name)` raises `KeyError`.
- Only the thread that created a processor and the threads that got it with `get_shared()` may enter it; any other thread raises `ValueError`.
- Threads in a shared graph take turns: each read or write locks the graph, and a getter keeps the lock while it runs, so a value is computed once.
- A thread's default cache is freed when the thread ends.

**Don't `yield` or `await` inside a scope block.** While a generator or coroutine is suspended, its scope stays on the thread's stack, so whatever runs next on the thread runs inside it: the generator's caller, or another asyncio task. Blocks can then also exit out of order:

```python
import pytest
from core_10x.scenario import Scenario
from core_10x.trait_definition import T, RT
from core_10x.traitable import NamedTraitable

class Instrument(NamedTraitable, name_trait='ticker'):
    ticker: str   = RT(T.ID)
    price:  float = RT()

def stream_prices(scenario, tickers):
    with Scenario(scenario):
        yield from (Instrument(t).price for t in tickers)   # wrong: yields inside the scope

ibm = Instrument(ticker='IBM')
with Scenario('base'):
    ibm.price = 258.0

stream = stream_prices('base', ['IBM'])
assert next(stream) == 258.0
assert ibm.price == 258.0   # the caller is inside 'base' while the stream is suspended

with pytest.raises(ValueError, match='Mismanaged XControl block'):
    with Scenario('other'):
        next(stream, None)  # 'base' exits while 'other' is on top
```

Instead, compute inside the scope and `yield` or `await` outside it. A generator enters its scope once per item:

```python
def stream_prices(scenario, tickers):
    s = Scenario(scenario)
    for t in tickers:
        with s:
            price = Instrument(t).price
        yield price             # outside the scope
```

A coroutine awaits first and then enters its scope:

```python
async def shocked_price(ticker, scenario='base'):
    shock = await fetch_shock(ticker)   # any I/O, outside the scope
    with Scenario(scenario):
        return Instrument(ticker).price + shock
```

A `@contextmanager` function or a pytest fixture is the exception: its `yield` hands the scope to the caller on purpose.

```python
import pytest
from core_10x.exec_control import GRAPH_ON

@pytest.fixture
def graph_on():
    with GRAPH_ON():
        yield
```

Breaking this rule is not reliably reported. Code that runs inside a suspended generator's or coroutine's scope gets no error; only blocks that exit out of order raise `Mismanaged XControl block`.

## Traitable Store

Traitable Store is essential for persistence and data management. 
The storage context is used for finding and loading traitables.

### Per-class store association

You can associate particular Traitable classes (or modules) with specific store instances. 
The framework resolves the store for a class via `TsClassAssociation` and `NamedTsStore` — create and persist those traitables in your main store so each class or module maps to a logical store name and URI. 
This allows different Traitable subclasses to use different stores (e.g. different databases or backends such as MongoDB vs PostgreSQL).

### Renaming or Moving a Storable Class

A storable class's default collection name is not simply `cls.__name__` — it comes from `PackageRefactoring.find_class_id(cls)` (`core_10x/package_refactoring.py`). Renaming a class, or moving it to a different module, normally changes its canonical name (`module.path.ClassName`) and therefore the collection it reads and writes — silently orphaning anything already persisted under the old name.

`PackageRefactoring.move_class(old_path, new_path)` avoids that: it remaps the class's existing collection id to the new canonical name and persists the mapping in a generated `_refactoring.py` module inside the relevant top-level package.

```python
from core_10x.package_refactoring import PackageRefactoring

# Register the move before renaming FooBar -> FooBaz (or moving it to a new module),
# so anything already persisted under the old name stays reachable:
PackageRefactoring.move_class(
    'mypackage.foo.FooBar',
    'mypackage.foo_baz.FooBaz',
)
```

Run this once — it writes/updates `mypackage/_refactoring.py` — then rename the class/module in code as usual.

**When you need this**: only when the class already has real persisted data that must stay reachable under the old collection. If the class's data is routinely regenerated (e.g. via a dev-data creation script), a plain rename is simpler and this step isn't required.

**Related**: `PackageRefactoring.remove_class(canonical_class_name)` deletes a mapping; `PackageRefactoring.register_top_level_packages(*names)` opts a top-level package into refactoring tracking in the first place.

### Storage Context and Traitable Creation

Storage context is required for traitable creation because the constructor needs to:
1. Construct the ID from ID traits
2. Look for existing instances in memory and storage
3. Set additional trait values if no shared instance is found

```python
from infra_10x.mongodb_store import MongoStore
from core_10x.traitable import Traitable, T
from datetime import date

class Person(Traitable, keep_history=False):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    dob: date = T()

# Storage context is required for traitable creation
with MongoStore.instance(hostname="localhost", dbname="myapp"):
    # Constructor uses storage to find existing instances
    person = Person(first_name="Alice", last_name="Smith")
    person.dob = date(1990, 5, 15)
    person.save()  # Persists to the traitable store
```

### Traitable Finding Methods

Traitable store provides several methods for finding and loading traitables:

#### Load by ID

```python
from core_10x.traitable_id import ID
from infra_10x.mongodb_store import MongoStore
from core_10x.traitable import Traitable, T

class Person(Traitable):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)

# Load a specific traitable by ID (requires storage context)
with MongoStore.instance(hostname="localhost", dbname="myapp"):
    person_id = ID("Alice|Smith")  # ID for endogenous traitable
    person = Person.load(person_id)
    if person:
        assert person.first_name == "Alice"
        assert person.last_name == "Smith"
    else:
        assert False, "Person not found"
```

#### Load Multiple IDs

```python
from core_10x.traitable_id import ID
from infra_10x.mongodb_store import MongoStore
from core_10x.traitable import Traitable, T
from core_10x.trait_filter import f,IN
from datetime import date

class Person(Traitable, keep_history=False):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    dob: date = T()

# First, create and save multiple people (requires storage context)
with MongoStore.instance(hostname="localhost", dbname="myapp"):
    person1 = Person(first_name="Alice", last_name="Smith")
    person1.dob = date(1990, 5, 15)
    person1.save()
    
    person2 = Person(first_name="Bob", last_name="Johnson")
    person2.dob = date(1985, 3, 20)
    person2.save()

    # Load multiple traitables by their IDs
    person_ids = ["Alice|Smith", "Bob|Johnson"]
    people = Person.load_many(f(_id=IN(person_ids)))
    assert len(people) == 2
    assert people[0].first_name == "Alice"
    assert people[0].last_name == "Smith"
    assert people[1].first_name == "Bob"
    assert people[1].last_name == "Johnson"

    # Loading again: reload=False keeps an unsaved value, the default replaces it
    person1.dob = date(1991, 1, 1)
    Person.load_many(f(_id=IN(person_ids)), reload=False)
    assert person1.dob == date(1991, 1, 1)
    Person.load_many(f(_id=IN(person_ids)))
    assert person1.dob == date(1990, 5, 15)
```

`load` and `load_many` refresh objects that are already in memory: their stored traits get the store's values, and values
set but not saved are lost. Pass `reload=False` to keep those objects as they are; a `load_many` filter still matches
stored values.

#### Filters

```python
from core_10x.trait_filter import f, GT, AND
from infra_10x.mongodb_store import MongoStore
from core_10x.traitable import Traitable, T
from datetime import date

class Person(Traitable, keep_history=False):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)
    dob: date = T()

with MongoStore.instance(hostname="localhost", dbname="myapp"):
    Person.delete_collection()
    Person(first_name="Alice", last_name="Smith",  dob=date(1991, 3, 1),  _replace=True).save()
    Person(first_name="Bob",   last_name="Smith",  dob=date(1985, 6, 15), _replace=True).save()
    Person(first_name="Carol", last_name="Jones",  dob=date(1993, 9, 10), _replace=True).save()

    # Simple filter: all Smiths
    smith_people = Person.load_many(f(last_name="Smith"))
    assert len(smith_people) == 2

    # Range filter: born after 1990
    young_people = Person.load_many(f(dob=GT(date(1990, 1, 1))))
    assert len(young_people) == 2  # Alice and Carol

    # Compound filter: Smiths born after 1990
    young_smiths = Person.load_many(
        AND(f(last_name="Smith"), f(dob=GT(date(1990, 1, 1))))
    )
    assert len(young_smiths) == 1
    assert young_smiths[0].first_name == "Alice"
```

#### Find Existing Instance

The `existing_instance` method takes the same ID traits as the constructor but only finds: it raises `ValueError` when no instance with that ID exists, or returns `None` with `_throw=False`:

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Person(Traitable):
    first_name: str = T(T.ID)
    last_name: str = T(T.ID)

with CACHE_ONLY():  # or MongoStore.instance(...)
    Person(first_name="Alice", last_name="Smith").save()
    assert Person.existing_instance(first_name="Alice", last_name="Smith").first_name == "Alice"
    assert Person.existing_instance(first_name="Nobody", last_name="Smith", _throw=False) is None
    try:
        Person.existing_instance(first_name="Nobody", last_name="Smith")
    except ValueError:
        pass
    else:
        assert False, "existing_instance raises by default"
```

#### Take an Object out of Memory (low-level)

An object with an ID stays in the memory of the scope that made it, where `existing_instance` finds it even if it was never saved. `evict_from_cache()` takes it out: memory is then as if the object had never been constructed there. A stored object is loaded again at the next request, and unsaved changes are lost. Values computed from the object are invalidated.

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Draft(Traitable):
    name: str = T(T.ID)
    text: str = T('')

with CACHE_ONLY():
    draft = Draft(name="a", text="tried and not wanted", _update=True)
    assert Draft.existing_instance(name="a", _throw=False) is not None
    draft.evict_from_cache()
    assert Draft.existing_instance(name="a", _throw=False) is None
    assert Draft(name="a").text == ''  # a new, empty object
```

It is a low-level call:

- The handle it is called on becomes unusable (`RuntimeError`).
- The kernel does not track handles. Another handle to the same object, used afterwards, makes an empty object appear under its ID, so the caller must hold the only one.
- Only the scope that made the object can evict it; from an inner scope, or on an object with no ID yet, the call raises `ValueError`. A kept inner scope (a named `Scenario`) that used the object keeps its own copy of it.

### SaveIfChanged — Auto-save Modified Traitables

`SaveIfChanged` is a context manager that tracks every `Traitable` whose trait values are set inside the block and calls `save()` on each one when the block exits. It removes the need to sprinkle explicit `.save()` calls through business code and keeps related saves grouped into a single atomic unit (when transactions are enabled).

```python
from core_10x.traitable import Traitable, T
from core_10x.ts_store import SaveIfChanged
from infra_10x.mongodb_store import MongoStore

class Person(Traitable):
    first_name: str = T(T.ID)
    last_name:  str = T(T.ID)
    age:        int = T()

with MongoStore.instance(hostname='localhost', dbname='myapp'):
    alice = Person(first_name='Alice', last_name='Smith')
    bob   = Person(first_name='Bob',   last_name='Jones')

    with SaveIfChanged() as tracker:
        alice.age = 30           # tracked
        bob.age   = 42           # tracked
        assert set(tracker.tracked_objects()) == {alice, bob}  # both Alice and Bob are saved on exit
```

The `tracker` exposes `tracked_objects()` — the full list of `Traitable` instances that had a trait assigned inside the block (in insertion order). Non-storable traitables are still reported by `tracked_objects()` but not saved. Once `save()` (or `reload()`) succeeds and covers every currently tracked object — i.e. no `classes` filter left something untouched — `tracked_objects()` is cleared, so reusing the same tracker for a later, unrelated edit doesn't redundantly re-save what was already persisted.

#### Filtering by class

Pass a sequence of `Traitable` classes to restrict **which** tracked objects are saved. The filter is an `isinstance` check, so **subclasses of any listed class are saved as well**. Tracked objects that are not an instance of any listed class are still reported by `tracker.tracked_objects()` but are not saved:

```python
from core_10x.ts_store import SaveIfChanged
from core_10x.traitable import Traitable, T
from infra_10x.mongodb_store import MongoStore

class Person(Traitable):
    first_name: str = T(T.ID)
    last_name:  str = T(T.ID)
    age:        int = T()

class Employee(Person):           # subclass of Person
    salary: float = T()

class Other(Traitable):
    key:   str = T(T.ID)
    value: float = T()
    
with MongoStore.instance(hostname='localhost', dbname='myapp'):
    alice = Person(first_name='Alice', last_name='Smith')
    employee = Employee(first_name='Bob', last_name='Smith')
    other = Other(key='x')
    with SaveIfChanged([Person]) as tracker:
       alice.age      = 31           # saved on exit (Person)
       employee.age   = 40           # saved on exit (Employee is-a Person)
       other.value    = 10          # tracked but NOT saved (not a Person)
```

If you need an exact-class match, pass every concrete class explicitly and avoid relying on the base class.

Every class passed to `SaveIfChanged` must be storable; otherwise it raises `RuntimeError('Classes passed to SaveIfChanged must be storable.')`.

#### Embedded objects

An embeddable Traitable is stored inside the object that holds it, so it is never saved by itself. When a trait of an embedded object is set inside the block, `SaveIfChanged` saves the object that holds it instead: directly, inside a `list`, `tuple`, `set` or `dict`, or through other embedded objects. It looks for the holder in the current scope only.

#### Saving from inside an inner scope

Inside a `Scenario` only a `ScenarioResult` may be saved (see [Taking results out of a Scenario](#taking-results-out-of-a-scenario)). A `save()` made inside any other inner scope, such as a bare `GRAPH_ON()`, writes what that scope sees. The outer scopes are not told. They still hold the old values and the old revision, so they have to `reload()` the object before they go on with it; a `save()` from an outer scope without a reload fails on the revision.

#### Transactions

When `EnvVars.use_ts_store_transactions` is enabled (set `XX_USE_TS_STORE_TRANSACTIONS=1` — see [Configuration](#configuration)), `SaveIfChanged` opens one transaction per distinct store touched by the saved objects. If any individual `save()` fails (the context manager calls `.throw()` on the returned `RC`), **all** saves in the block are rolled back as a single unit:

```python
# With XX_USE_TS_STORE_TRANSACTIONS=1
from core_10x.ts_store import SaveIfChanged
from core_10x.traitable import Traitable, T
from infra_10x.mongodb_store import MongoStore

class Person(Traitable):
    first_name: str = T(T.ID)
    last_name:  str = T(T.ID)
    age:        int = T()
    
with MongoStore.instance(hostname='localhost', dbname='myapp'):
    alice = Person(first_name='Alice', last_name='Smith')
    bob = Person(first_name='Bob', last_name='Smith')

    try:
       with SaveIfChanged([Person]):
          alice.age = 31
          bob.age   = -5            # suppose Person.age_verify rejects negatives
    except RuntimeError:            # → save() raises on bob; the transaction aborts and alice.age is NOT persisted
        pass
```

Without transaction support, any successful saves preceding the failure remain persisted — pick the mode that matches your durability needs.

### Declarative collection indexes

Storable `Traitable` classes can declare indexes for their backing collections using the `s_indices` class attribute:

```python
from core_10x.traitable import Traitable, T, Index
from datetime import datetime

class LogEntry(Traitable):
    ts: datetime = T()
    level: str = T()
    message: str = T()

    s_indices = [
        Index('idx_ts', 'ts'),
        Index('idx_level_ts', [('level', 1), ('ts', -1)]),
        Index('idx_unique_msg', 'message', unique=True),
    ]
```

- `Index(name, spec, **kwargs)` — `spec` is either a single trait name or a list of `(name, direction)` tuples.
- Extra kwargs are passed through to the store's index API.
- Indexes declared on base classes are inherited.

Manual creation via `collection().create_index(...)` is still supported when needed. Indexes are created on first write.

### Traitable store-side traits

Some fields must be authoritative in the Traitable Store (timestamp of the write, authenticated store user). Mark them with trait flags rather than assigning them in application code before `save()`:

| Flag | Type | On save |
|------|------|---------|
| `T.TS_TIME` | `datetime` | `TsStore.add_ts(field, T.TS_TIME, …)` → stamped in `save`/`save_new` (server time / `$$NOW` / SQL `current_timestamp` when available) |
| `T.TS_USER` | `str` | `TsStore.add_ts(field, T.TS_USER, …)` → authenticated store user applied on save |

`T.TS_TIME` and `T.TS_USER` are exclusive bits; `T.TS` is their mask (`TS_TIME | TS_USER`). Use `flags_on(T.TS)` for “any store-side field”, and exact kind checks such as `(flags & T.TS) == T.TS_USER` when both bits must not be set. Behavior:

- **Not sent by the client** — `serialize_traits` omits any trait with `T.TS`.
- **Marked on save (default)** — default `Traitable.post_serialize` walks `TS_*` traits and calls `TsStore.add_ts`, which only records intent in a `_ts_fields` side channel. Overrides may mark only some traits (or none). The collection `save` / `save_new` path applies server operators (or materializes) and strips `_ts_fields` before persistence.
- **Hydrated on the client after `save()`** — the store returns post-write values for stamped fields with the new revision; no `reload()` required for the writer. Only fields present in the save result are applied (unmarked traits are not errors).
- **Not a change by itself** — a save that changes nothing else writes nothing, even by another user: the revision and the stored values stay. When something else changes, every marked field is set afresh.
- **Loaded like normal stored fields** — also present when other clients load or reload the document (if they were written).
- **Must be storable** — not `RT()` / `RUNTIME`; integrity checks enforce type and storability.

```python
from datetime import datetime
from core_10x.traitable import Traitable, T, EventBase

class AuditEvent(Traitable, keep_history=False):
    kind: str = T(T.ID)
    # Optional custom names — any trait can use the flags:
    recorded_at: datetime = T(T.TS_TIME)
    recorded_by: str = T(T.TS_USER)

# EventBase already declares the conventional pair used by history and event collections:
#   _at:  datetime = T(T.TS_TIME)
#   _who: str      = T(T.TS_USER)
assert EventBase.trait('_at').flags_on(T.TS)
```

Use `EventBase` when you want those standard field names and the default `_at` index; use the flags directly when you need different names or only one of the two.

### Revision history

Storable traitables keep a revision history **by default**. Each successful `save()` that advances `_rev` also writes a snapshot to a companion `{collection}#history` store as a dynamically generated `TraitableHistory` class. History entries include store-side `_at` (timestamp) and `_who` (authenticated store user) fields.

Opt out with `keep_history=False` on the class definition, for example `class Person(Traitable, keep_history=False):`. Note, that by default traitable classes declared with `keep_history=False` are immutable (i.e. can only be persisted once). This behavior can be disabled by also specifying `immutable=False`.

**Querying history**

| Method | Purpose                                                                                                                          |
|--------|----------------------------------------------------------------------------------------------------------------------------------|
| `Cls.history(...)` | Iterable of revision dicts (newest first). Pass `_deserialize=True` for `TraitableHistory` instances with a `.traitable` getter. |
| `Cls.latest_revision(traitable_id, timestamp=None, deserialize=False)` | Latest revision at or before `timestamp` (or the newest revision when `timestamp` is omitted).                                   |
| `Cls.as_of(traitable_id, as_of_time)` | Load a point-in-time view of a traitable into the shared cache.                                                                  |
| `Cls.restore(traitable_id, timestamp=None, save=False)` | Restore cached trait values from history; pass `save=True` to persist the rollback.                                              |
| `AsOfContext(as_of_time, traitable_classes=[...])` | Scope trait reads (and nested loads for listed classes or their subclasses) to a historical point in time.                       |

```python
from datetime import date
from infra_10x.mongodb_store import MongoStore
from core_10x.traitable import AsOfContext, Traitable, T

class Config(Traitable):
    name: str = T(T.ID)
    value: int = T()

with MongoStore.instance(hostname='localhost', dbname='myapp'):
    Config.delete_collection()
    if Config.s_history_class:
        Config.s_history_class.delete_collection()

    cfg = Config(name='main', value=1, _replace=True)
    cfg.save()
    first_rev = cfg._rev

    cfg.value = 2
    cfg.save()

    by_rev = {entry['_traitable_rev']: entry for entry in Config.history()}
    assert by_rev[first_rev]['value'] == 1
    assert by_rev[cfg._rev]['value'] == 2
    assert '_at' in by_rev[first_rev]
    assert '_who' in by_rev[first_rev]

    snapshot_time = by_rev[first_rev]['_at']
    Config.restore(cfg.id(), timestamp=snapshot_time)
    assert cfg.value == 1

    cfg.reload()
    assert cfg.value == 2

    with AsOfContext(snapshot_time, [Config]):
        assert Config.existing_instance(name='main').value == 1
```

Each class in `traitable_classes` must keep history: listing one with `keep_history=False` raises `ValueError`. A class covered only through a listed base class, such as the default `Traitable`, is read as of that time if it keeps history, and as current data if it doesn't:

```python
from datetime import datetime, timezone
import pytest
from infra_10x.mongodb_store import MongoStore
from core_10x.traitable import AsOfContext, Traitable, T

class Setting(Traitable, keep_history=False):
    name: str = T(T.ID)
    value: int = T()

before_save = datetime.now(timezone.utc).replace(tzinfo=None)

with pytest.raises(ValueError, match='does not keep history'):
    AsOfContext(before_save, [Setting])

with MongoStore.instance(hostname='localhost', dbname='myapp'):
    Setting.delete_collection()
    Setting(name='retries', value=3, _replace=True).save().throw()

    with AsOfContext(before_save):  # all classes; Setting keeps no history, so it reads current data
        assert Setting.existing_instance(name='retries').value == 3
```


## Relational Database (RelDb)

`RelDb` is a `Resource`-conformant wrapper around an [ibis](https://ibis-project.org) connection, giving relational databases the same `with`-block lifecycle as `TsStore`.  
The `query()` method returns an ibis `Table` for lazy, composable SQL; `insert()` writes a Polars `DataFrame` directly via ADBC for efficient bulk loads.

```python
import os
import polars as pl
from core_10x.rel_db import RelDb

with RelDb.instance_from_uri(analytics_db_uri) as db:
   # query — returns an ibis Table; chain ibis operations before executing
   tbl = db.query('prices')
   df = tbl.filter(tbl.symbol == 'AAPL').to_polars()
   df.write_parquet('prices.parquet')

   # drop and recreate a table
   db.drop_table('prices')

# insert must be called outside the context manager (uses ADBC, not the ibis connection)
df = pl.read_parquet('prices.parquet')
RelDb.instance_from_uri(analytics_db_uri).insert('prices', df, if_exists='replace')
os.remove('prices.parquet')
```

`query()` raises `ibis.common.exceptions.TableNotFound` if the table does not exist.  Pass `_throw=False` to get `None` instead:

```python
from core_10x.rel_db import RelDb

with RelDb.instance_from_uri(analytics_db_uri) as db:
   tbl = db.query('prices', _throw=False)
   if tbl is not None:
    ...
```

Each outermost `with` block connects anew. Blocks on the same URI can be nested: the inner ones use the outer one's connection, so wrap a run of many short reads in one `with` to connect once. `insert()` must stay outside all of them. On DuckDB, read a streamed result (`to_pyarrow_batches()`) to the end before the next query, in a nested block too: that query silently cuts it off.

If the reads are spread over code that opens its own `with` blocks, or over several databases, wrap the run in `with RelDb.batch():`. It opens nothing itself; each connection opened inside it stays open until the batch ends.

### RelDb with Vault credentials

`RelDb.instance_from_uri` does not use the vault: it connects with the credentials it is given, in the URI or as `username` and `password`.

To connect with credentials from the vault, use a **named resource**: store the URI once in the main store, then open it by logical name with no URI in application code. `resource_instance()` looks up your credentials for that URI in the vault (`XX_MAIN_VAULT_URI` must be set); if none are registered, it uses the URI as it is.

```python
from core_10x.traitable import NamedRelDbResource

# One-time setup — saved to the main store (XX_MAIN_TS_STORE_URI).
NamedRelDbResource.new_or_replace(logical_name='analytics-db', uri=analytics_db_uri).save()

# At runtime — connects with your credentials from the vault, if registered.
with NamedRelDbResource.existing_instance(logical_name='analytics-db').resource_instance() as db:
    tbl = db.query('prices', _throw=False)
```

Register credentials once using `xx-admin-save-user-credentials`.  See the **Vault and Credential Management** section below for the full workflow.

---

## UI Framework Integration

`py10x-core` provides seamless UI framework switching between Rio and Qt6 with specialized components for traitable editing:

### Traitable Editor

Edit individual traitables with automatic form generation:

```python
from core_10x.code_samples.person import Person
from ui_10x.traitable_editor import TraitableEditor, TraitableView
from infra_10x.mongodb_store import MongoStore

# Create a person traitable
with MongoStore.instance(hostname='localhost', dbname='test'):
    person = Person(first_name='Sasha', last_name='Davidovich')
    
    # Create editor with custom view
    view = TraitableView.modify(Person)
    editor = TraitableEditor.editor(person, view=view)
    
    # Show dialog for editing
    result = editor.dialog(save=True).exec()
```

The editor builds its form from UI hints declared with each trait: the `// 'text'` tooltip, a `Ui(...)` widget, label and flags such as `Ui.READ_ONLY`, the `T.HIDDEN` flag, a `*_choices` method for a pick list, and a `*_style_sheet` method for colors that follow the value:

```python
from core_10x.traitable import Traitable, T, RT, Ui

class Order(Traitable):
    order_id: str = RT(T.ID, Ui(flags=Ui.READ_ONLY))  // 'shown, not editable'
    side: str     = RT('BUY', Ui.choice('Buy/Sell'))
    qty: int      = RT(0)
    audit: str    = RT(T.HIDDEN)  // 'not shown in editors'

    def side_choices(self, trait) -> tuple:
        return ('BUY', 'SELL')

    def qty_style_sheet(self) -> dict:
        return {Ui.FG_COLOR: 'red' if self.qty < 0 else 'green'}

o = Order(order_id='o1')
o.qty = -5
assert Order.trait('side').ui_hint.label == 'Buy/Sell'
assert o.get_choices(Order.trait('side')) == ('BUY', 'SELL')
assert o.get_style_sheet(Order.trait('qty')) == {Ui.FG_COLOR: 'red'}
```

### Collection Editor

Edit collections of traitables with full CRUD operations:

```python
from core_10x.code_samples.person import Person
from ui_10x.collection_editor import Collection, CollectionEditor
from ui_10x.utils import UxDialog, ux
from infra_10x.mongodb_store import MongoStore

# Initialize UI framework
ux.init()

with MongoStore.instance(hostname='localhost', dbname='test'):
    # Create collection of Person traitables
    collection = Collection(cls=Person)
    
    # Create collection editor
    editor = CollectionEditor(coll=collection)
    widget = editor.main_widget()
    
    # Show in dialog
    dialog = UxDialog(widget)
    dialog.exec()
```

### Framework Selection

`UI_PLATFORM` selects the backend, `'Qt6'` or `'Rio'`; any other value raises `ImportError`. When it is unset, the
backend is Rio if `rio` is already imported and Qt6 otherwise. It is read once, on the first import of a UI module such
as `ui_10x.utils`:

```python
import os
os.environ['UI_PLATFORM'] = 'Rio'    # or 'Qt6'
```


## Advanced Features

### Named Constants

`py10x-core` provides powerful named constant systems for type-safe enumerations and flags:

#### Basic Named Constants

```python
from core_10x.named_constant import NamedConstant

class Status(NamedConstant,default_labels=True,lowercase_values=True):
    ACTIVE = ()
    INACTIVE = 'inact'
    PENDING = ()
# Usage
status = Status.ACTIVE
assert status.label == "Active"
assert status.value == 'active'
assert Status.INACTIVE.value == 'inact'
```

A tuple gives both the label and the value:

```python
from core_10x.named_constant import NamedConstant

class WeightUnit(NamedConstant):
    LB = ('lb', 1.0)  # (label, value)
    KG = ('kg', 2.205)

assert WeightUnit.KG.label == 'kg' and WeightUnit.KG.value == 2.205
```

#### Enums

```python
from core_10x.named_constant import Enum

class Priority(Enum,seed=1):
    LOW = ()
    MEDIUM = () 
    HIGH = ()
    CRITICAL = 'CRIT'

# Auto-generated integer values
assert Priority.LOW.value == 1
assert Priority.MEDIUM.value == 2
assert Priority.HIGH.value == 3
assert Priority.CRITICAL.value == 4
assert Priority.CRITICAL.label == 'CRIT'
```

#### Enum Bits (Flags)

```python
from core_10x.named_constant import EnumBits

class Permissions(EnumBits):
    READ = ()
    WRITE = ()
    EXECUTE = ()

# Bitwise operations
user_perms = Permissions.READ | Permissions.WRITE
assert user_perms.value == 3  # 3 (binary: 11)

# Check permissions
assert user_perms & Permissions.READ  # User has read access
```

#### Lookup by name

`NamedConstant.item(symbol_name)` returns the constant for a given string key, or `None` if not found — useful when deserializing values from external sources:

```python
from core_10x.named_constant import Enum

class Priority(Enum, seed=1):
    LOW = ()
    MEDIUM = ()
    HIGH = ()

assert Priority.item('HIGH') is Priority.HIGH
assert Priority.item('UNKNOWN') is None
```

#### Named Callables

`NamedCallable` is a `NamedConstant` whose values are callables.  Each member wraps a function that can be stored, compared, and serialized by name.

```python
from core_10x.named_constant import NamedCallable

class Aggregator(NamedCallable):
    SUM  = lambda items: sum(items)
    MEAN = lambda items: sum(items) / len(items)

assert Aggregator.SUM([1, 2, 3]) == 6
assert Aggregator.MEAN([1, 2, 3]) == 2.0
```

For one-off wrapping of an anonymous callable (e.g. inside a factory method that accepts a plain `lambda`) use `NamedCallable.just_func`:

```python
from core_10x.named_constant import NamedCallable

double = NamedCallable.just_func(lambda x: x * 2)
assert double(5) == 10
```

#### ClassTrait — trait as a named callable

`ClassTrait` is a special `NamedCallable` that wraps a single trait of a `Traitable` class.  Calling it on an instance returns the trait's value — equivalent to `lambda obj: obj.some_trait`, but with a name, a class reference, and full serialization support.

You obtain a `ClassTrait` by accessing `.T.trait_name` on the **class** (not on an instance):

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.named_constant import NamedCallable
from core_10x.trait import ClassTrait
from core_10x.traitable import Traitable, T, RT


class Item(Traitable):
    name:  str   = RT(T.ID)
    price: float = RT(0.0)
    qty:   int   = RT(1)


get_price = Item.T.price          # ClassTrait — bound to Item.price

assert isinstance(get_price, ClassTrait)
assert isinstance(get_price, NamedCallable)
assert get_price.name == 'price'
assert get_price.cls is Item
assert get_price.trait is Item.trait('price')


item = Item(name='apple')
item.price = 1.5
assert get_price(item) == 1.5   # callable: returns item.price

item.price = 2.0
assert get_price(item) == 2.0   # reflects live value
```

`ClassTrait` is serializable — `ct.serialize(embed=False)` emits `[class_id, trait_name]` and `ClassTrait.deserialize(data)` reconstructs it.  This means a `ClassTrait` stored on a `NamedCallable`-typed trait can be saved to the Traitable Store and loaded back without losing any information — unlike a plain `lambda`, which cannot be serialized at all.

**`.T` accessor reference — all forms:**

| Expression | Returns | Typical use |
|---|---|---|
| `instance.T.name` | `BoundTrait(instance, trait)` | `GraphDeps` root node |
| `Cls.T.name` | `ClassTrait` (callable, serializable) | feature extraction, bucketizers, `NamedCallable` slots |
| `Cls.T.name.trait` | raw `Trait` (a `BTrait`) | `GraphDeps.perturb()` when no trait from `deps()` at hand |
| `Cls.T('name')` | raw `Trait` (a `BTrait`) — equivalent, shorter | same; `Cls.trait('name', throw=True)` also works |

#### NamedConstantValue and NamedConstantTable

`NamedConstantValue` maps every member of a `NamedConstant` class to an associated value, giving attribute-style access by constant name or by the constant itself.

```python
from core_10x.named_constant import NamedConstant, NamedConstantValue

class Color(NamedConstant):
    RED   = ()
    GREEN = ()
    BLUE  = ()

palette = NamedConstantValue(Color, RED='#FF0000', GREEN='#00FF00', BLUE='#0000FF')

assert palette[Color.RED]   == '#FF0000'
assert palette['GREEN']     == '#00FF00'
assert palette.BLUE         == '#0000FF'
```

`NamedConstantTable` extends `NamedConstantValue` to a two-dimensional structure: each *row* is keyed by one `NamedConstant` class and each *column* by another.  Rows are tuples whose elements are looked up by column constant.

```python
from core_10x.named_constant import NamedConstant, NamedConstantTable

class Asset(NamedConstant):
    CASH   = ()
    EQUITY = ()
    BOND   = ()

class Attr(NamedConstant):
    RISK_WEIGHT = ()
    LIQUID      = ()

table = NamedConstantTable(
    Asset, Attr,
    CASH   = (0.0,  True),
    EQUITY = (1.0,  True),
    BOND   = (0.5, False),
)

assert table[Asset.EQUITY][Attr.RISK_WEIGHT] == 1.0
assert table['CASH']['LIQUID'] is True
assert table.primary_key(Attr.LIQUID, False) is Asset.BOND
```

`NamedConstantTable.extend` creates a new table that adds rows from a *subclass* of the row constant, preserving all existing rows:

```python
from core_10x.named_constant import NamedConstant, NamedConstantTable

class BaseAsset(NamedConstant):
    CASH   = ()
    EQUITY = ()

class Attr(NamedConstant):
    RISK_WEIGHT = ()

base_table = NamedConstantTable(BaseAsset, Attr, CASH=(0.0,), EQUITY=(1.0,))

class ExtAsset(BaseAsset):
    COMMODITY = ()

ext_table = base_table.extend(ExtAsset, COMMODITY=(0.8,))

assert ext_table[ExtAsset.CASH][Attr.RISK_WEIGHT]      == 0.0
assert ext_table[ExtAsset.COMMODITY][Attr.RISK_WEIGHT] == 0.8
```

### Traitable Filters

Traitable filters provide powerful querying capabilities:

```python
from core_10x.trait_filter import f, EQ, GT, LT, AND, OR
from core_10x.traitable import Traitable, T
from core_10x.named_constant import NamedConstant
from infra_10x.mongodb_store import MongoStore


class Status(NamedConstant):
    ACTIVE = ()
    INACTIVE = ()

class Person(Traitable,keep_history=False):
    status: Status = T(Status.ACTIVE)
    age: int = T()
    salary: float = T()

with MongoStore.instance(
    hostname="localhost",
    dbname="myapp", 
):
    Person.delete_collection() # delete all existing entries from store, if any
    
    # create a few examples
    Person(age=15,salary=1000).save()
    Person(age=20,salary=10000).save()
    Person(age=30,salary=100000).save()
    Person(age=40,salary=1000000).save()
    Person(age=50,status=Status.INACTIVE).save()
    
    # Simple filters
    active_users = Person.load_many(f(status=EQ(Status.ACTIVE)))
    assert len(active_users) == 4
    adults = Person.load_many(f(age=GT(18)))
    assert len(adults) == 4
    
    # Complex filters
    filtered = Person.load_many(
        f(
            OR(
                f(salary = LT(50000)),
                f(salary = GT(100000))
            ),
            status=EQ(Status.ACTIVE),
            age=GT(18),
        )
    )
    assert len(filtered) == 2

```

### Class Introspection

A traitable class describes itself: `Cls.trait(name)` returns one trait (`None` if unknown), `Cls.traits(flags_on=..., flags_off=...)` iterates traits filtered by flags (`flags_on` matches any of the bits), and `Cls.describe_class()` returns a JSON-compatible summary, one `Trait.describe()` dict per trait. Reserved traits such as `_rev` are included unless filtered out with `T.RESERVED`.

```python
from datetime import date
from core_10x.traitable import Traitable, T, RT

class Person(Traitable):
    first_name: str = T(T.ID)  // 'given name'
    last_name: str  = T(T.ID)  // 'family name'
    dob: date       = T()      // 'date of birth'
    full_name: str  = RT()

    def full_name_get(self) -> str:
        return f'{self.first_name} {self.last_name}'

assert Person.is_storable() and Person.is_id_endogenous()
assert [t.name for t in Person.traits(flags_on=T.ID)] == ['first_name', 'last_name']
assert [t.name for t in Person.traits(flags_off=T.RESERVED | T.RUNTIME)] == ['first_name', 'last_name', 'dob']

dob = Person.trait('dob')
assert dob.data_type is date and dob.ui_hint.tip == 'date of birth'
assert Person.trait('full_name').has_custom_getter()

traits = {d['name']: d for d in Person.describe_class()['traits']}
assert traits['dob'] == {'name': 'dob', 'type': 'date', 'flags': [], 'tip': 'date of birth'}
assert traits['full_name']['flags'] == ['RUNTIME'] and traits['full_name']['getter']
```

`describe_class()` needs a stable class id, so it fails for a class defined in a script's `__main__`; define the class in an importable module.

### Trait Modifications

`M(flag)` re-declares an inherited trait with a different flag without replacing the trait entirely. The most common use is promoting a non-ID trait to an ID trait in a subclass — making identity more specific — or the reverse. The subclass gets a distinct ID space from its parent while still inheriting its other traits. `M()` also takes a new description (`// '...'`) or a new default; a default in a subclass overrides an inherited getter (a default and a getter in the same class is an error).

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T, M

class Person(Traitable,keep_history=False):
    name: str = T()  // 'name'
    age: int = T()
    retirement_age: int = T()

    def retirement_age_get(self) -> int:
        return 67

class IdentifiedPerson(Person):
    # Promote name to an ID trait in this subclass, and re-describe it
    name: str = M(T.ID) // 'unique name'
    retirement_age: int = M(default=60)

with CACHE_ONLY():
    person = Person(name='John', age=10, _replace=True)
    person2 = IdentifiedPerson(name='John', age=11, _replace=True)
    assert person.id()!=person2.id()
    assert (person.retirement_age, person2.retirement_age) == (67, 60)
    assert IdentifiedPerson.trait('name').ui_hint.tip == 'unique name'
```

### Bundles — Subclasses Sharing a Collection

A `Bundle` is a `Traitable` whose subclasses (its **members**) all live in the **same collection** as the bundle base, regardless of their concrete class.  The first concrete subclass of `Bundle` becomes the *bundle base*; every further subclass inherits the base's `collection` and is registered as a member of that base.

To make polymorphic load/save work across one shared collection, members also need a class identifier in the serialized record.  `Bundle` provides this for free, with two flavors selected by the `members_known` keyword on the bundle base:

| Mode | Serialized class id | Resolved on read via |
|------|---------------------|----------------------|
| `members_known=True` | `cls.__name__` (short name only) | dict lookup on `base.s_bundle_members` |
| `members_known=False` *(default)* | full `PackageRefactoring` class id | `PackageRefactoring.find_class(...)` |

Use `members_known=True` when the set of subclasses is closed (e.g. instrument types in a trading book) — the serialized form is compact and stable as long as the short class name does not change.  Use the default when the set is open or extended by external packages.

Because members share one collection, the serialized class id also leads every bundle class's endogenous ID (`Circle|c1` below), so members with equal ID traits do not collide.  Renaming a `members_known=True` member therefore changes its instances' IDs as well as their `_cls`.

#### Example — closed member set

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Bundle, T

class Shape(Bundle, members_known=True):
    name: str = T(T.ID)

class Circle(Shape):
    radius: float = T()

class Square(Shape):
    side: float = T()

# The bundle base is the first concrete subclass of Bundle.
assert Shape.s_bundle_base is Shape
assert Circle.s_bundle_base is Shape
assert Square.s_bundle_base is Shape

# Members are registered under their short class name.
assert set(Shape.s_bundle_members) == {'Circle', 'Square'}

# serialize_class_id() returns the short name; deserialize_class_id()
# round-trips through the bundle base.
assert Circle.serialize_class_id() == 'Circle'
assert Shape.deserialize_class_id('Circle') is Circle
assert Shape.deserialize_class_id('Square') is Square

# Members share the bundle base's collection.
assert Circle.collection() is Shape.collection() is Square.collection()

# Members are constructed and persisted like any other Traitable.
with CACHE_ONLY():
    c = Circle(name='c1', _replace=True)
    c.radius = 2.0
    s = Square(name='s1', _replace=True)
    s.side = 3.0

    # The class id leads the ID: equal names in different members do not collide.
    assert c.id().value == 'Circle|c1'
    assert Square(name='c1').id().value == 'Square|c1'
```

#### Example — open member set (default)

```python
from core_10x.traitable import Bundle, T
from core_10x.package_refactoring import PackageRefactoring

class Vehicle(Bundle):
    plate: str = T(T.ID)

class Car(Vehicle):
    doors: int = T()

# Without members_known=True there is no member registry...
assert Vehicle.s_bundle_members is None

# ...and serialization uses the full PackageRefactoring class id.
class_id = Car.serialize_class_id()
assert class_id == PackageRefactoring.find_class_id(Car)
assert isinstance(class_id, str) and 'Car' in class_id
```

`Vehicle.deserialize_class_id(class_id)` then returns `Car` by routing through `PackageRefactoring.find_class(...)`.

#### Storable members

Every member subclass must be **storable** — i.e. it must contribute (or inherit) at least one stored ID trait.  A non-storable member is rejected at class creation:

```python
import pytest

from core_10x.traitable import Bundle

class _Abstract(Bundle, members_known=True):
    pass  # no ID traits, hence not storable - allowed only for the base

with pytest.raises(RuntimeError, match='is not storable'):
    class _NoIdMember(_Abstract):
        pass  # still no ID trait -> rejected
```

The bundle *base* itself is exempt from this check, which lets you define an abstract base that contributes no traits and have storable members supply the concrete ID.

### TraitableHeir — Inheriting Trait Values from a Grantor

`TraitableHeir` (`core_10x.traitable_heir`) lets one instance take its trait values from another — its **grantor**, held in the `_grantor` trait — while overriding just the values that differ. For example, ICE Futures Europe lists a WTI crude contract that copies the NYMEX contract's size, currency and tick, but is cash-settled against the NYMEX price instead of delivered physically at Cushing.

The rules:

- **Heir traits** are the traits with neither a custom getter nor a default value (listed in `cls.s_grantor_traits`). Traits with a getter or a default are computed or defaulted as usual and are never inherited.
- An heir trait that is **not set** on the heir returns the grantor's value of the **same-named** trait; it is `XNone` when there is no grantor or the grantor's class has no such trait. The grantor may be any `Traitable`, including another heir (chains work).
- Setting the trait on the heir **overrides** the grantor; `invalidate_value(name)` drops the override.
- To keep heirs from ever storing their own value of a trait the grantor stores, redeclare it as runtime in the heir's class (`days_to_settle: int = M(T.RUNTIME)`): an override then lives only in memory, and a reloaded heir follows the grantor again.
- Reads track the grantor, so changing the grantor (or reassigning `_grantor`) is reflected immediately.
- `serialize_object()` **omits unset heir traits**, so a saved heir stores only its own overrides plus a reference to its grantor, and keeps following the grantor after reload.

```python
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import T, XNone
from core_10x.traitable_heir import TraitableHeir

class FuturesConventions(TraitableHeir):
    mkt_name: str       = T(T.ID)
    exchange: str       = T()        # heir trait
    currency: str       = T()        # heir trait
    contract_size: int  = T()        # heir trait, barrels
    tick_size: float    = T()        # heir trait, currency per barrel
    settlement: str     = T('CASH')  # has a default - not inherited

with CACHE_ONLY():
    nymex = FuturesConventions(
        mkt_name='WTI NYMEX', exchange='NYMEX', currency='USD', contract_size=1000, settlement='PHYSICAL', _replace=True
    )
    ice = FuturesConventions(mkt_name='WTI ICE', _grantor=nymex, exchange='ICE Futures Europe', _replace=True)

    assert (ice.currency, ice.contract_size) == ('USD', 1000)   # inherited
    assert ice.exchange == 'ICE Futures Europe'                  # own override
    assert ice.settlement == 'CASH'                              # own default, not the grantor's 'PHYSICAL'

    nymex.tick_size = 0.01
    assert ice.tick_size == 0.01                                 # follows the grantor

    # Only own values are serialized; inherited ones are resolved through `_grantor` on read.
    data = ice.serialize_object()
    assert 'contract_size' not in data and data['exchange'] == 'ICE Futures Europe'

    assert FuturesConventions(mkt_name='Brent ICE').contract_size is XNone   # no grantor yet
```

To opt a trait out of inheritance, give it a default or a getter.

### Logger and Performance Timing

#### PerfTimer

`PerfTimer` is a lightweight context manager that measures wall-clock elapsed time in nanoseconds using `time.perf_counter_ns`.

```python
from core_10x.logger import PerfTimer

with PerfTimer() as t:
    total = sum(range(1_000_000))

assert t.elapsed == t.end - t.start  # nanoseconds
assert t.elapsed > 0
```

After the block, three attributes are available on the timer object:

| Attribute | Type | Description |
|-----------|------|-------------|
| `start` | `int` | `perf_counter_ns()` at entry |
| `end` | `int` | `perf_counter_ns()` at exit |
| `elapsed` | `int` | `end - start` (nanoseconds) |

#### LOG — Structured Asynchronous Logging

`LOG` provides a thin, level-filtered interface for structured application logging.  Messages are dispatched asynchronously via an `mp.Queue` to a background `Logger` subprocess (`logger_process`) that persists each entry as a `LogMessage` Traitable to a `TsStore`.

**Persistence target** — set `EnvVars.log_ts_store_uri` (env var `XX_LOG_TS_STORE_URI` — see [Configuration](#configuration)) to a Traitable Store URI (`mongodb://…`, `postgresql://…`, …) to enable persistence; if the variable is not set, messages are printed to stdout only and not stored.

**Lifecycle** — call once at application startup and shutdown:

```python
from core_10x.logger import LOG

LOG.begin('my_app', LOG.DETAILED)   # idempotent: no-op if a Logger is already active
# ... application runs ...
LOG.end()                            # sends shutdown signal; subprocess drains queue and exits
```

`LOG.begin` is **idempotent** — calling it a second time does nothing (the existing `Logger` is kept).  `LOG.end` calls `shutdown()` on the active logger (drains the queue, joins the subprocess) and resets the global logger to `None`, so a subsequent `LOG.begin` starts a fresh logger.

**Log levels** — only messages at or below the configured level are put on the queue:

| Constant | `.value` | When to use |
|----------|----------|-------------|
| `LOG.BRIEF` | 0 | Essential messages only (errors, lifecycle events) |
| `LOG.MEDIUM` | 1 | Standard operational messages |
| `LOG.DETAILED` | 2 | Detailed trace of significant operations |
| `LOG.VERBOSE` | 3 | Full debug output |

**Emitting messages**:

```python
from core_10x.logger import LOG

LOG.begin('my_app', LOG.VERBOSE)
LOG.BRIEF('application started')      # always written at level BRIEF or above
LOG.MEDIUM({'action': 'login'})       # payload can be any Python object
LOG.DETAILED('processing request')
LOG.VERBOSE({'raw': True, 'data': 42})
LOG.end()
```

Each `LogMessage` record (a `Traitable` with `custom_collection=True, keep_history=False`) stores:

| Trait | Type | Content |
|-------|------|---------|
| `ns` | `int` | `perf_counter_ns()` at call time — also the ID trait |
| `level` | `int` | Log level value |
| `mem_pc` | `float` | Process memory % at call time (`psutil`) |
| `num_threads` | `int` | Thread count at call time (`psutil`) |
| `payload` | `Any` | Value passed to the log call |

**Testing with a stub logger** — unit tests should not start a real `Logger` subprocess unless you intend an end-to-end check. For synchronous tests of `LOG.*`, use **`stub_log_module_logger`** from **`core_10x.testlib.stub_logger`** (it installs a `StubLogLogger` that records payloads in `.received`, then restores the previous global `LOGGER`). With pytest under `core_10x/`, prefer the **`stub_log_logger`** fixture from **`core_10x.testlib.fixtures`** (re-exported in **`core_10x/conftest.py`**); see **`core_10x/unit_tests/test_logger.py`**.

```python
from core_10x.logger import LOG
from core_10x.testlib.stub_logger import stub_log_module_logger

with stub_log_module_logger(LOG.VERBOSE.value) as stub:
    LOG.BRIEF('hello')
    assert stub.received[0]['payload'] == 'hello'
```

## Vault and Credential Management

`py10x-core` includes a built-in credential vault so that database passwords and other secrets never appear in source code or environment variables.  The vault works with **all `Resource` types** — `TsStore` (MongoDB, PostgreSQL, DuckDB, …), `RelDb` (any ibis-supported database), and any custom `Resource` subclass.

There are two user-facing patterns for connecting with credentials from the vault:

**Pattern 1 — direct URI, `TsStore` only** (simplest; good for dev or when the URI is already an environment variable):

```python
from core_10x.traitable import Traitable

with Traitable.store_from_uri('mongodb://localhost/authenticated') as store:
    ...
```

If the server requires authentication, your credentials for that URI are taken from the vault.
`instance_from_uri`, whether on a store class or on `RelDb`, never uses the vault: it connects with the credentials it is given.

**Pattern 2 — `NamedResource` + class associations** (recommended for production; no URI in application code; the pattern for `RelDb`):

Name → URI mappings are persisted as `NamedTsStore` (or another `NamedResource` subclass, e.g. `NamedRelDbResource`) records in the main store.  `TsClassAssociation` records then map Traitable classes or modules to logical store names.
At runtime, Traitable classes are transparently stored to or loaded from the traitable store as defined in `TsClassAssociation`.

See **[NamedResource and class associations](#namedresource-and-class-associations)** below.

### Concepts

| Component | What it is |
|-----------|-----------|
| **Vault** | A dedicated authenticated `TsStore` (MongoDB, PostgreSQL, or another authenticating backend) that stores encrypted credentials. URI set via `XX_MAIN_VAULT_URI`. See [`docs/VAULT_SECURITY_DESIGN.md`](docs/VAULT_SECURITY_DESIGN.md). |
| **`VaultUser`** | One record per user, keyed by OS user name (`user_id`). Holds an RSA-2048 key pair: the public key in plain text, the private key wrapped with PKCS8 AES using a scrypt-derived key from the user's **master password**. |
| **`VaultResourceAccessor`** | One record per *(user, resource type, resource URI)* triple. Holds the login name and the resource password RSA-OAEP-SHA256-encrypted with that user's public key. |
| **`SecKeys`** | Low-level helper: RSA-OAEP encryption/decryption (`cryptography` library) + OS keyring integration (`keyring` library) for the master password and vault login/password. |

### Security model

```
OS keyring (user's machine)          Vault database (shared server)
────────────────────────────         ──────────────────────────────────
master_password                      VaultUser.public_key          (plain text)
vault_login / vault_password         VaultUser.private_key_encrypted  (scrypt → PKCS8 AES, master password)
                                     VaultResourceAccessor.password   (RSA-OAEP-SHA256, public_key)
```

- The master password **never leaves the user's machine** — it is stored in the OS keyring and used locally to unlock the private key.
- Users encrypt their own resource passwords to their public key (`xx-user-save-credentials`). A vault admin can encrypt a secret they hold for someone else (`xx-admin-save-user-credentials`); they cannot decrypt another user's vault.
- Vault login/password are also in the OS keyring; they are sent to the vault store for authentication.

### `NamedResource` and class associations

`NamedResource` is a `Bundle` that binds a logical name to a resource URI and resolves the live resource instance — with vault credentials when available.  
Each resource type has a built-in subclass: `NamedTsStore` for `TsStore`, `NamedRelDbResource` for `RelDb` and `NamedOidc` for `OidcSecret`.

#### One-time setup (persisted in main store)
```python
from core_10x.traitable import NamedTsStore, TsClassAssociation

# Register named stores — URI is stored here, not in application code.
# These records are persisted in the main store (XX_MAIN_TS_STORE_URI).
NamedTsStore.new_or_replace(logical_name='trades-db',    uri='duckdb://db.example.com/trades').save()
NamedTsStore.new_or_replace(logical_name='analytics-db', uri='duckdb://db.example.com/analytics').save()

# Associate a module (or class) with a logical store name.
# Resolution walks bottom-up: class name → module → parent packages.
TsClassAssociation.new_or_replace(py_canonical_name='myapp.models',           ts_logical_name='trades-db').save()
TsClassAssociation.new_or_replace(py_canonical_name='myapp.analytics.models', ts_logical_name='analytics-db').save()
```
#### At runtime

With `XX_MAIN_TS_STORE_URI` set, every `Traitable` class automatically uses the store its module is associated with (defaults to `XX_MAIN_TS_STORE_URI` if no association found). 
No URI or store handle anywhere in application code:

```python
from core_10x.traitable import Traitable, T, EventBase

class Position(Traitable):
    symbol: str = T(T.ID)
    qty: int = T()

Position.__module__ = 'myapp.models'  # for illustration only, matches TsClassAssociation

class AnalyticsReport(Traitable):
    name: str = T(T.ID)

AnalyticsReport.__module__ = 'myapp.analytics.models'# for illustration only, matches TsClassAssociation

assert Position.store().db_name() == 'trades' # from previously saved TsClassAssociation 
assert AnalyticsReport.store().db_name() == 'analytics' # from previously saved TsClassAssociation 
assert EventBase.store() is Traitable.main_store() # does not match any TsClassAssociation, goes to main store
```

#### Using `NamedResource` for non-TsStore resources

```python
from core_10x.traitable import NamedRelDbResource

# Save the mapping once to the main store.
# analytics_db_uri is a fixture variable; replace with your real URI in production.
NamedRelDbResource.new_or_replace(logical_name='analytics-db', uri=analytics_db_uri).save()

# At runtime — resolved from the main store; vault credentials applied if configured.
named = NamedRelDbResource.existing_instance(logical_name='analytics-db')
with named.resource_instance() as db:
    tbl = db.query('prices', _throw=False)
```


### CLI onboarding tools

Entry points for the admin/user setup workflow:

| Command | Who runs it | What it does |
|---------|-------------|--------------|
| `xx-vault-setup-roles` | DB superuser | Part I: collections + roles. `--vault-admin` for first admin. Part II step 2: `--worker` with exact OS login. Do not use stock `xxUser` on the vault. |
| `xx-user-init` / `--new-user` | New user (first machine) | Prompts for vault login, vault password, and new master password; generates RSA key pair; stores credentials in vault and OS keyring |
| `xx-user-init --new-machine` | Same user on a new machine | Proves the existing master password against the vault private key; seeds the local OS keyring only (no key rotation) |
| `xx-user-status` | Any user | Prints OS login (`[0]`) for vault account naming, then vault/keyring health checks |
| `xx-user-save-credentials` | Any user | Saves or rotates a resource password for the caller only (out-of-band password or a self-generated token) |
| `xx-admin-save-user-credentials` | Vault admin | Encrypts a resource password with another user's public key and stores it in the vault |

See **[`docs/USER_ONBOARDING_AUTH.md`](docs/USER_ONBOARDING_AUTH.md)** — Part I (vault deployment) and Part II (per-user onboarding), with an information-flow diagram.

### Relevant environment variables

| Variable | Purpose |
|----------|---------|
| `XX_MAIN_VAULT_URI` | URI of the vault TsStore (where `VaultUser` and `VaultResourceAccessor` records are kept) |

## Configuration

`py10x-core` centralises runtime configuration in the **`EnvVars`** facility (`core_10x.environment_variables.EnvVars`). 
Every configuration point is a typed class attribute backed by an environment variable with the prefix **`XX_`**. 
Values are read from the environment on first access, coerced to the declared type, cached, and optionally passed to a side-effect hook.

### Accessing a configured value

Each attribute is exposed in two forms:

| Form | Returns | Typical use |
|------|---------|-------------|
| `EnvVars.foo` | the converted value (read from `$XX_FOO` or default) | routine reads |
| `EnvVars.var.foo` | a `Var` wrapper with `.value`, `.attr_name`, boolean truthiness, and `.check(predicate=None, err='is not defined')` | required-variable checks with a readable diagnostic |

```python
from core_10x.environment_variables import EnvVars
from core_10x.xdate_time import XDateTime

# Plain read — returns the converted value (or the declared default).
uri = EnvVars.main_ts_store_uri

# Required-variable check — raises ValueError with the full env-var name if empty.
try:
    uri = EnvVars.var.main_ts_store_uri.check(err='must point at a running Traitable Store')
except ValueError:  # → ValueError('XX_MAIN_TS_STORE_URI must point at a running Traitable Store') when unset
    pass

# Predicate form — .check() takes an optional (value) -> bool callable.
try:
    uri = EnvVars.var.main_ts_store_uri.check(lambda v: v.startswith('mongodb:'), err='must be a valid mongodb uri')
except ValueError:
    pass

# EnvVars.var_name() computes the env var name from a Var or attribute name.
assert EnvVars.var_name(EnvVars.var.main_ts_store_uri) == 'XX_MAIN_TS_STORE_URI'
assert EnvVars.var_name('main_ts_store_uri')           == 'XX_MAIN_TS_STORE_URI'
```

> Pre-0.1.5 code used `EnvVars.assert_var.<name>` (which raised `AssertionError`). That API has been removed — use `EnvVars.var.<name>.check()` instead.

### Declaring your own `EnvVars` subclass

The same machinery is reusable in any package. Subclass `_EnvVars` with a unique `env_name` and declare typed attributes:

```python
from core_10x.environment_variables import _EnvVars

class MyAppVars(_EnvVars, env_name='MYAPP'):
    host:   str  = 'localhost'      # default literal
    port:   int  = 5432             # default literal; override with MYAPP_PORT=8080
    debug:  bool = False             # default literal; override with MYAPP_DEBUG=1
    secret: str                      # no default → must define secret_get()

    def secret_get(self) -> str:
        """Computed default when MYAPP_SECRET is unset."""
        return 'changeme'

    @classmethod
    def port_apply(cls, value: int) -> None:
        """Side-effect hook invoked once per first access after conversion."""
        ...  # e.g. reconfigure a connection pool

assert MyAppVars.port == 5432                          # or MYAPP_PORT if set
MyAppVars.var.secret.check(err='required for auth')    # raises ValueError if empty
```

**Rules:**

- `env_name='MYAPP'` is required; the env var for attribute `foo` is `MYAPP_FOO` (uppercased).
- Each attribute must either have a default value **or** a `<name>_get(self)` method that computes one.
- Supported declared types: `bool`, `int`, `float`, `str`, `date`, `datetime`. The string value of the env var is coerced by `ast.literal_eval` and wrapped in the declared type (so `'1'` → `True` for `bool`, `1` for `int`, `1.0` for `float`).
- An optional `<name>_apply(cls, value)` classmethod runs on first access after conversion — use it to push the value into external state (e.g. `XDateTime.set_default_format`).
- Values are cached by `global_cache`. Tests can clear a cached attribute with `object.__getattribute__(EnvVars, '<name>').fget.clear()` (see `core_10x/unit_tests/test_environment_variables.py`).

### Value coercion

`bool`, `int`, and `float` env-var strings are evaluated with `ast.literal_eval` and then wrapped in the declared type, giving strict typing:

| Declared type | `'1'` | `'0'` | `'True'` | `'False'` | `"'x'"` | `''` / unparseable |
|---------------|-------|-------|----------|-----------|---------|--------------------|
| `bool` | `True` | `False` | `True` | `False` | `True`  | `TypeError` |
| `int`  | `1`    | `0`    | `TypeError` | `TypeError` | `TypeError` | `TypeError` |
| `float`| `1.0`  | `0.0`  | `TypeError` | `TypeError` | `TypeError` | `TypeError` |

`str` values are passed through verbatim. `date` and `datetime` values are parsed via `XDateTime.str_to_date` / `XDateTime.str_to_datetime`.

### Built-in `XX_*` environment variables

The shipping `EnvVars` class declares the following configuration points (all optional; defaults apply when the env var is unset):

| Environment variable | Attribute | Type | Default | Purpose |
|----------------------|-----------|------|---------|---------|
| `XX_BUILD_AREA` | `build_area` | `str` | current OS user name | Logical build area used by resource and vault lookup. |
| `XX_PARENT_BUILD_AREA` | `parent_build_area` | `str` | `'dev'` | Parent of the build area; composed into `sdlc_area`. |
| `XX_SDLC_AREA` | `sdlc_area` | `str` | `f'{build_area}/{parent_build_area}'` | Combined SDLC area identifier. |
| `XX_MASTER_PASSWORD_KEY` | `master_password_key` | `str` | `'XX_MASTER_PASSWORD'` | Name of the env var that holds the vault master password. |
| `XX_MAIN_TS_STORE_URI` | `main_ts_store_uri` | `str` | `''` | Default global Traitable Store URI used by storable traitables — see [Connecting to stores](#connecting-to-stores). |
| `XX_MAIN_VAULT_URI` | `main_vault_uri` | `str` | `''` | URI of the vault TsStore (where `VaultUser` and `VaultResourceAccessor` records are kept). |
| `XX_LOG_TS_STORE_URI` | `log_ts_store_uri` | `str` | `''` | Traitable Store URI for `LOG` persistence (see [LOG — Structured Asynchronous Logging](#log--structured-asynchronous-logging)); when unset, log messages go to stdout only and are not persisted. |
| `XX_FUNCTIONAL_ACCOUNT_PREFIX` | `functional_account_prefix` | `str` | `'xx'` | Prefix identifying functional accounts in usernames. |
| `XX_GRAPH_ON` | `graph_on` | `bool` | `False` | When `True`, `core_10x` enters `GRAPH_ON()` on import — see [GRAPH_ON](#graph_on---dependency-tracking-and-caching). |
| `XX_USE_TS_STORE_TRANSACTIONS` | `use_ts_store_transactions` | `bool` | `False` | Wrap multi-save operations in TsStore transactions — applies to history-keeping saves, multi-object `save()` cascades (`BSaveRefs.NEW_ONLY` / `BSaveRefs.ALL`), and [`SaveIfChanged`](#saveifchanged--auto-save-modified-traitables). Requires a transaction-capable backend (e.g. MongoDB replica set or PostgreSQL). |
| `XX_DATE_FORMAT` | `date_format` | `str` | `XDateTime.FORMAT_ISO` | Default date format; applied to `XDateTime.set_default_format` on first access via the `date_format_apply` hook. |

## Basket and Bucket Facility

The **Basket / Bucket** facility provides a composable, aggregation-ready container
for any collection of `Traitable` objects.  It separates *how objects are grouped*
(via `Bucketizer` strategies) from *what is computed on the groups* (via aggregator
callables), and works naturally with the trait dependency graph.

### Core Concepts

| Term | What it is |
|------|-----------|
| `Bucket` | An atomic container that holds `(member, qty)` pairs. Three shapes — see [Bucket shapes](#bucket-shapes) below. |
| `Basket` | A higher-level container that owns one or more `Bucket` instances, routes incoming objects into the correct bucket via `Bucketizer` strategies, and exposes aggregation via trait lifting. |
| `Bucketizer` | A strategy object that maps each object to a *bucket tag*.  Four factory methods: `by_class`, `by_feature`, `by_range`, `by_breakpoints`. |
| `Basketable` | A mixin for `Traitable` types that contain other `Traitable` objects (e.g. a `Portfolio` that holds `Position`s): implement `members_qtys()` so that `contents(basket)` can recursively walk the hierarchy and deposit the leaf objects — with accumulated quantities — into a `Basket` — see [Basketable](#basketable--hierarchical-traversal). |

### Quick Start

Create a `Basket`, add objects, then split them into named groups with a `Bucketizer`:

```python
from core_10x.basket import Basket, Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()
    species: str = T()

with CACHE_ONLY():
    fido = Animal(name='fido')
    fido.weight = 20.0
    fido.species = 'canine'

    kitty = Animal(name='kitty')
    kitty.weight = 4.0
    kitty.species = 'feline'

    # Step 1 — collect objects into a basket (no bucketing yet)
    basket = Basket(base_class=Animal)
    basket.add(fido)
    basket.add(kitty, qty=2.0)  # qty lets you weight members

    for member, qty in basket.the_bucket.members_qtys():
        print(member.name, qty)
    # fido 1.0 / kitty 2.0

    # Step 2 — add a bucketizer to split members by weight range
    # Animal.T.weight is a ClassTrait — equivalent to lambda a: a.weight but serializable
    bz = Bucketizer.by_range(Animal, Animal.T.weight,
                             ['light', 0.0, 10.0],
                             ['heavy', 10.0, 1e9])
    basket.bucketizers = [bz]
    basket.add(fido)
    basket.add(kitty, qty=2.0)

    for tag, bucket in basket.tags_buckets():
        names = [m.name for m in bucket.members()]
        print(tag, '->', names)
    # ('heavy',) -> ['fido'] / ('light',) -> ['kitty']
```

### Bucket shapes

Each physical `Bucket` (`BucketDict`, `BucketSet`, or `BucketList`) stores **who** is in the bucket and **how much** of each member. The shape fixes **how members are keyed** and **how quantities combine** when you insert the same logical member again.

| Shape | Implementation | Same `Traitable` added twice | Order preserved? | Typical use |
|-------|----------------|------------------------------|------------------|-------------|
| **`BUCKET_SHAPE.DICT`** (`BucketDict`, **default** for `Basket`) | `dict[Traitable, float]` | Quantities **add** (e.g. two adds of the same position → one row, larger qty) | Yes (insertion order) | **Risk / P/L** style: weighted holdings, lot sizes, net exposure per instrument |
| **`BUCKET_SHAPE.SET`** (`BucketSet`) | `set` | Second insert is a no-op; each member appears **once** with reported qty **1.0** | No | **Membership** only: “which names appear under this book?” without caring about weight |
| **`BUCKET_SHAPE.LIST`** (`BucketList`) | `list` | **Duplicate entries** allowed; each insert appends with qty **1.0** (qty parameter is ignored) | Yes (insertion order) | **Explicit duplicates**: two legs of a trade referencing the same instrument kept as separate rows; any workflow where the same object must occupy multiple positions in a sequence |

> **`DICT` and `LIST` vs `SET`:** `DICT` and `LIST` both preserve insertion order and support meaningful quantity-based aggregation — `DICT` accumulates fractional quantities per unique member, `LIST` counts each insertion as a separate row with qty 1.0. The distinction between them is merge behavior: `DICT` folds repeated inserts into one entry (summing quantities), `LIST` keeps them as independent rows. `SET` is different from both: it is a pure membership tracker — quantities are always 1.0, repeated inserts are no-ops, and order is not preserved.

**Choosing a shape:** use **DICT** whenever quantities must aggregate per identity (the common case); use **SET** when you only need unique membership; use **LIST** only when the same object must appear as multiple independent entries.

**Where the shape is set**

1. **`Basket` subclass** — `class MyBasket(Basket, bucket_shape=BUCKET_SHAPE.SET): ...`
2. **Default** — plain `Basket(...)` uses **DICT**.
3. **`Basketable` mixin on the content class** — if the content class itself mixes in `Basketable` and declares `bucket_shape=...`, any `Basket` whose `base_class` is that class automatically uses the same shape — see [Basket subclass vs Basketable mixin](#basket-subclass-vs-basketable-mixin) below.

Example: behavior of the three bucket types on the same member:

```python
from core_10x.basket import BucketDict, BucketList, BucketSet
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Lot(Traitable):
    name: str = T(T.ID)

with CACHE_ONLY():
    x = Lot(name='XYZ')

    d = BucketDict()
    d._insert(x, 2.0)
    d._insert(x, 1.0)
    assert dict(d.members_qtys())[x] == 3.0  # summed

    s = BucketSet()
    s._insert(x, 1.0)
    s._insert(x, 999.0)  # still one member; set semantics
    assert len(list(s.members_qtys())) == 1

    lst = BucketList()
    lst._insert(x, 1.0)
    lst._insert(x, 1.0)
    assert len(list(lst.members_qtys())) == 2  # two members
```

### Bucketizers

Without a bucketizer every member lands in a single `the_bucket`.  A `Bucketizer` adds a
grouping dimension: it maps each incoming object to a *tag*, and the basket maintains one
`Bucket` per distinct tag.  You then iterate over `(tag, bucket)` pairs with `tags_buckets()`,
or use trait lifting to get per-tag aggregated results.

```python
from core_10x.basket import Basket, Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()
    species: str = T()

with CACHE_ONLY():
    fido = Animal(name='fido')
    fido.species = 'canine'
    kitty = Animal(name='kitty')
    kitty.species = 'feline'

    basket = Basket(base_class=Animal)
    bz = Bucketizer.by_feature(Animal, Animal.T.species)
    basket.bucketizers = [bz]

    basket.add(fido)
    basket.add(kitty)

    for tag, bucket in basket.tags_buckets():
        print(tag, [m.name for m in bucket.members()])
    # ('canine',)  ['fido']
    # ('feline',)  ['kitty']
```

Multiple bucketizers produce *compound tuple keys* — one element per bucketizer, in order:

```python
from core_10x.basket import Basket, Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T
from core_10x.xinf import XInf

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()

class Dog(Animal):
    breed: str = T()

with CACHE_ONLY():
    basket = Basket(base_class=Animal)
    bz1 = Bucketizer.by_class(Animal)
    bz2 = Bucketizer.by_range(Animal, Animal.T.weight, ['light', 0, 50], ['heavy', 50, XInf])
    basket.bucketizers = [bz1, bz2]
    # Example tag shape: (Dog, 'heavy'), (Dog, 'light'), ...
```

#### Factory methods


#### `by_class` — split on the Python class

```python
from core_10x.basket import Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Animal(Traitable):
    name: str = T(T.ID)

class Dog(Animal):
    breed: str = T()

class Cat(Animal):
    indoor: bool = T()

with CACHE_ONLY():
    bz = Bucketizer.by_class(Animal)  # tag = exact class
    bz = Bucketizer.by_class(Animal, Dog, Cat)  # only Dog/Cat pass; others excluded
```

#### `by_feature` — split on an arbitrary callable

The second argument can be either a **`ClassTrait`** (`Animal.T.species`) or a **plain callable** (lambda / named function).  Prefer `ClassTrait` for direct trait reads — it carries the trait name and is fully serializable, so a `Basket` with such a `Bucketizer` can be stored and reloaded.  Use a lambda or `NamedCallable` only when the feature is a computed value that cannot be expressed as a single trait read.

```python
from core_10x.basket import Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()
    species: str = T()

with CACHE_ONLY():
    # Preferred: ClassTrait — serializable, equivalent to lambda a: a.species
    bz = Bucketizer.by_feature(Animal, Animal.T.species)
    bz = Bucketizer.by_feature(Animal, Animal.T.species, 'canine', 'feline')

    # Lambda still needed for computed / derived values
    bz = Bucketizer.by_feature(
        Animal,
        Animal.T.weight,
        bucket_tag_calc=lambda w: 'heavy' if w > 50 else 'light',
    )
```

#### `by_range` — split on numeric ranges

Each range spec is either a `list` (inclusive upper bound) or `tuple`
(exclusive upper bound).  Use `XInf` for positive infinity and `-XInf` for negative infinity.

```python
from core_10x.basket import Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T
from core_10x.xinf import XInf

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()

with CACHE_ONLY():
    bz = Bucketizer.by_range(
        Animal,
        Animal.T.weight,            # ClassTrait — serializable; lambda a: a.weight also works
        ('underweight', 0.0, 18.5),  # 0 <= w < 18.5
        ['normal', 18.5, 25.0],      # 18.5 <= w <= 25.0
        ['overweight', 25.0, XInf],  # 25.0 <= w <= inf
    )
```

#### `by_breakpoints` — split on sorted breakpoints

A compact alternative to `by_range` when all intervals are contiguous.  Each pair of adjacent breakpoints defines a **half-open `[low, high)` interval**: the lower bound is included, the upper bound is excluded, and a value exactly on a boundary belongs to the interval where it is the *lower* bound.  The only exception is the last interval when `include_last=True`, which becomes `[low, high]`.

```python
from core_10x.basket import Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T
from core_10x.xinf import XInf

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()

with CACHE_ONLY():
    # Two half-open intervals [0, 18.5) and [18.5, 25.0); values >= 25.0 → not bucketed
    bz = Bucketizer.by_breakpoints(Animal, Animal.T.weight, 0.0, 18.5, 25.0)

    # Add XInf to capture all values >= 25.0 in a third interval [25.0, ∞)
    bz = Bucketizer.by_breakpoints(Animal, Animal.T.weight, 0.0, 18.5, 25.0, XInf)

    # include_last=True closes the last finite interval: [18.5, 25.0]
    # Raises an error when the last breakpoint is XInf (no real value equals ∞)
    bz = Bucketizer.by_breakpoints(Animal, Animal.T.weight, 0.0, 18.5, 25.0, include_last=True)
```

### Adding a Bucketizer Incrementally

`add_bucketizer` re-partitions already-added members without requiring a rebuild:

```python
from core_10x.basket import Basket, Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T
from core_10x.xinf import XInf

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()

with CACHE_ONLY():
    fido = Animal(name='fido')
    fido.weight = 10.0
    kitty = Animal(name='kitty')
    kitty.weight = 60.0

    basket = Basket(base_class=Animal)
    basket.add(fido)
    basket.add(kitty)

    bz = Bucketizer.by_range(Animal, Animal.T.weight, ['light', 0, 50], ['heavy', 50, XInf])
    basket.add_bucketizer(bz)  # re-distributes members into the new buckets
```

Objects that do not match the new bucketizer's tags are silently dropped from
the re-partitioned basket.

### Trait Lifting and Aggregation

Accessing a trait name directly on a `Basket` *lifts* it across all members.  The return value depends on whether an `aggregator_class` is set:

| `aggregator_class` | No bucketizers | With bucketizers |
|--------------------|---------------|-----------------|
| **Provided** — member named after the trait (`AGG.WEIGHT` for `basket.weight`) | single aggregated value | `{tag: aggregated_value}` per bucket |
| **Not provided** | generator of `(value, qty)` pairs | `{tag: generator of (value, qty) pairs}` per bucket |

The aggregator callable receives a generator of `(value, qty)` tuples and returns a single value.

```python
from core_10x.basket import Basket, Bucketizer
from core_10x.exec_control import CACHE_ONLY
from core_10x.named_constant import NamedCallable
from core_10x.traitable import Traitable, T
from core_10x.xinf import XInf

class Animal(Traitable):
    name: str = T(T.ID)
    weight: float = T()

class AGG(NamedCallable):
    WEIGHT = lambda gen: sum(v * q for v, q in gen)

with CACHE_ONLY():
    fido = Animal(name='fido')
    fido.weight = 10.0
    kitty = Animal(name='kitty')
    kitty.weight = 5.0

    # With aggregator: returns a single aggregated value
    basket = Basket(base_class=Animal, aggregator_class=AGG)
    basket.add(fido, 1.0)
    basket.add(kitty, 2.0)
    total_weight = basket.weight  # AGG.WEIGHT((10.0,1.0),(5.0,2.0)) → 20.0

    # Without aggregator: returns a generator of (value, qty) pairs
    basket2 = Basket(base_class=Animal)
    basket2.add(fido, 1.0)
    basket2.add(kitty, 2.0)
    pairs = list(basket2.weight)  # [(10.0, 1.0), (5.0, 2.0)]

    # Members with a zero quantity stay, unless pruned
    basket.add(kitty, -2.0)  # 2.0 - 2.0
    assert len(list(basket.members_qtys())) == 2
    assert basket.pruned(1e-9).weight == 10.0  # kitty's weight is not read
```

If `bucketizers` are set, each return value above is wrapped in a `{tag: ...}` dict, one entry per bucket.

**Zero quantities.** A member whose quantities add up to zero stays in the basket, and aggregation still evaluates it. `basket.pruned(tol)` returns a new basket, with the same settings and bucketizers, without the members whose `abs(qty)` is at most `tol` (and without the buckets left empty), as at the end of the example above.

### Basketable — Hierarchical Traversal

`Basketable` is a mixin for `Traitable` classes that form a **containment hierarchy** — think a portfolio that holds sub-portfolios and books, each book holds trades, each trade holds instruments.  It lets you extract all instances of any node type from an arbitrary point in the tree with a single `contents(basket)` call, accumulating quantities as they propagate down.

Only **intermediate nodes** need to mix in `Basketable`.  Leaf nodes — objects that are directly collected into the basket — are plain `Traitable` classes and require no special treatment.

**Protocol** — two methods to implement on each intermediate node:

| Method | Purpose |
|--------|---------|
| `members_qtys()` | Yield `(child, qty)` pairs for this node's direct children |
| `is_member(obj)` | Return `True` if `obj` is a direct child of this node (optional — not called during `contents()` traversal) |

**Traversal rule** — `contents(basket, qty=1.0)` iterates `members_qtys()`.  For each `(child, child_qty)`:
- if `child` is an instance of `basket.base_class` → `basket.add(child, qty × child_qty)`
- otherwise → recurse: `child.contents(basket, qty × child_qty)`

Quantities **multiply down the path**, so a book with weight 0.5 in a portfolio scales all of its instrument positions by that factor.

Every intermediate node must be `Basketable`; if traversal reaches an object that is neither the target type nor `Basketable`, an error is raised.

```python
import itertools

from core_10x.basket import Basket, Basketable, BUCKET_SHAPE
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import Traitable, T, RT


# Leaf node — plain Traitable, no Basketable needed.
class Instrument(Traitable):
    ticker: str   = T(T.ID)
    price:  float = T()


# Trade owns a basket of instruments and delegates traversal to it.
class Trade(Traitable, Basketable, bucket_shape=BUCKET_SHAPE.DICT):
    name:        str    = T(T.ID)
    instruments: Basket = T()

    def members_qtys(self):
        return self.instruments.members_qtys()
    
    def is_member(self, obj: Basketable) -> bool:
        if self.instruments.all_buckets:
            return any(bucket.is_member(obj) for bucket in self.instruments.all_buckets.values())
        return self.instruments.the_bucket.is_member(obj)

# Book resolves its trades by name via a RT getter that returns a Basket of Trades.
class Book(Traitable, Basketable, bucket_shape=BUCKET_SHAPE.SET):
    name:        str    = T(T.ID)
    trade_names: list   = T()
    trades:      Basket = RT()

    def trades_get(self) -> Basket:
        basket = Basket(base_class=Trade)
        for n in self.trade_names:
            basket.add(Trade.existing_instance(name=n))
        return basket

    def members_qtys(self):
        return self.trades.members_qtys()

    def is_member(self, obj) -> bool:
        return self.trades.is_member(obj)


# Portfolio holds sub-portfolios and books in two separate Basket traits.
# members_qtys chains both so contents() traverses all branches.
class Portfolio(Traitable, Basketable, bucket_shape=BUCKET_SHAPE.SET):
    name:            str    = T(T.ID)
    book_names:      list   = T()
    portfolio_names: list   = T()
    books:           Basket = RT()
    portfolios:      Basket = RT()

    def books_get(self) -> Basket:
        basket = Basket(base_class=Book)
        for n in self.book_names:
            basket.add(Book.existing_instance(name=n))
        return basket

    def portfolios_get(self) -> Basket:
        basket = Basket(base_class=Portfolio, subclasses_allowed=False)
        for n in self.portfolio_names:
            basket.add(Portfolio.existing_instance(name=n))
        return basket

    def members_qtys(self):
        return itertools.chain(self.portfolios.members_qtys(), self.books.members_qtys())
    
    def is_member(self, obj) -> bool:
        return self.books.is_member(obj) or self.portfolios.is_member(obj)


with CACHE_ONLY():
    aapl = Instrument(ticker='AAPL')
    aapl.price = 189.0
    msft = Instrument(ticker='MSFT')
    msft.price = 420.0

    # Trade holds instruments in an embedded Basket (no specialized subclass needed).
    t1 = Trade(name='T1')
    t1.instruments = Basket(base_class=Instrument)
    t1.instruments.add(aapl, 10.0)
    t1.instruments.add(msft, 5.0)

    # Book references trades by name; the getter resolves them on access.
    book = Book(name='Equities')
    book.trade_names = ['T1']

    # Sub-portfolio P1 owns the equity book.
    p1 = Portfolio(name='P1')
    p1.book_names      = ['Equities']
    p1.portfolio_names = []

    # Top-level portfolio aggregates sub-portfolios (and could hold books directly too).
    top = Portfolio(name='Top')
    top.portfolio_names = ['P1']
    top.book_names      = []

    # Walk Top → P1 → Equities → T1 → Instrument, multiplying quantities at each level.
    instr_basket = Basket(base_class=Instrument)
    top.contents(instr_basket)

    qtys = dict(instr_basket.the_bucket.members_qtys())
    assert qtys[aapl] == 10.0
    assert qtys[msft] == 5.0
    
    assert p1.is_member(book)
    assert book.is_member(t1)
    assert t1.is_member(aapl)
    
    # Stop at Trade level — traversal does not descend further into Instruments.
    trade_basket = Basket(base_class=Trade)
    top.contents(trade_basket)
    assert trade_basket.is_member(t1)


```


## Best Practices

### 1. Trait Design

- Use `T()` for traits that need persistence and searching; `RT()` (or a bare annotation) for in-memory-only traits
- Use `T(T.ID)` for the minimum set of fields that uniquely identify an entity — ID traits determine global sharing
- Implement `_get` methods for computed/derived values; avoid storing values that can be derived
- Mark a computed trait `T.READ_ONLY` when it must always follow its getter; give it a setter only to set its inputs. A stored one is written for the store to search by, and is never loaded back
- Use `_set` methods to validate on assignment; use `_verify` methods for deferred per-trait validation and `post_verify()` for cross-trait checks (both run at `verify()` / `save()` time); mark required traits `T.NOT_EMPTY`
- Describe each trait with `// 'text'` — it is the UI tooltip and the `tip` in `describe_class()`
- Use converters (`_from_str`, `_from_any_xstr`) for transparent type coercion rather than manual casting at every call site

### 2. Object Identification

- Endogenous (`T(T.ID)` traits, same object across contexts) for entities whose state should be shared globally
- Exogenous (identity supplied from outside) for events and immutable records
- Anonymous (no ID traits) for embedded, transient data that is not looked up independently
- Keep ID traits stable — changing them changes the object's identity

### 3. Store Configuration

- Set `XX_MAIN_TS_STORE_URI` once (via the environment or an init script) instead of wrapping every call in `with MongoStore.instance(...):` — all storable traitables use it automatically
- Use `NamedTsStore` + `TsClassAssociation` to route different Traitable classes to different stores; URIs stay in the main store, not in application code
- Use `SaveIfChanged` when updating many objects in a batch — it saves only what actually changed, avoiding unnecessary writes

### 4. Relational Database

- Prefer `RelDb.instance_from_uri(uri)` for one-off queries and `NamedRelDbResource` for production code where the URI should not appear in application code, or where the credentials come from the vault (`instance_from_uri` does not use it)
- Use `db.query(table)` for lazy ibis expressions; materialize with `.execute()` only when the result is needed
- Use `db.insert(table, df)` with a Polars `DataFrame` for efficient bulk loads via ADBC

### 5. Vault and Credential Management

- Complete vault [Part I deployment](docs/USER_ONBOARDING_AUTH.md#part-i--vault-deployment) once (`xx-vault-setup-roles`), then [Part II](docs/USER_ONBOARDING_AUTH.md#part-ii--per-user-onboarding) per user (`xx-user-init`, `xx-user-save-credentials` / `xx-admin-save-user-credentials`). After that, `resource_instance()` resolves credentials automatically and no passwords appear in code or environment variables
- The vault works with every `Resource` type: `TsStore`, `RelDb`, and any custom subclass; the same workflow applies to all of them

### 6. Testing

- Use the `main_test_store` pytest fixture (from `core_10x.testlib.fixtures`) to activate an in-memory `DuckDbStore` as the main store for the entire test module — no external database required
- Use the `stub_log_logger` fixture (same module, re-exported in `core_10x/conftest.py`) or the `stub_log_module_logger` context manager from `core_10x.testlib.stub_logger` to test `LOG.*` without a subprocess
- Use `CACHE_ONLY()` for lightweight unit tests that exercise trait logic without needing persistence or global object sharing
- Make each test (or test module) self-contained: set up and tear down its own data rather than relying on state left by other tests

For running the full test suite (mongo tests skip when unreachable), see [CONTRIBUTING.md § Testing](CONTRIBUTING.md#testing).

## Next Steps

### 1. Explore Examples

- Interactive tour: [`docs/notebooks/getting_started.py`](docs/notebooks/getting_started.py)
  [![Open in molab](https://marimo.io/molab-shield.svg)](https://molab.marimo.io/github/10x-software/py10x/blob/main/docs/notebooks/getting_started.py/server)
  — a [marimo](https://marimo.io) notebook (reactive Python cells that re-run when their inputs change; similar to Jupyter).
  The badge opens it on [molab](https://docs.marimo.io/guides/molab/), which prompts you to sign in or create a free account —
  or run locally with `uvx marimo edit --sandbox docs/notebooks/getting_started.py`
- Check out `core_10x/code_samples/` for more examples
- Look at `ui_10x/examples/` for UI integration examples
- Review `core_10x/manual_tests/` for advanced usage patterns

### 2. Run Tests

See [CONTRIBUTING.md § Testing](CONTRIBUTING.md#testing) for commands (`uv run pytest`, suite paths).

### 3. Build Your Application

- Start with simple traitables and basic traits
- Add ID traits for global sharing when needed
- Implement getter/setter methods as needed
- Use UI components for traitable editing
- Use traitable store for persistence

### 4. Join the Community

- Join our [Discord](https://discord.gg/m7AQSXfFwf) for discussion and support
- Check GitHub Issues for known problems
- Contribute to the project via pull requests

## Resources

- **Documentation**: [README.md](https://github.com/10x-software/py10x/blob/main/README.md)
- **Companion packages**:
  - [`xxcommon/README.md`](https://github.com/10x-software/py10x/blob/main/xxcommon/README.md) — finance-oriented helpers built on `core_10x`: `Calendar`, `RDate` (tenors / business-day rolls), and `Curve` / `DateCurve`.
- **Contributing**: [CONTRIBUTING.md](https://github.com/10x-software/py10x/blob/main/CONTRIBUTING.md)
- **Release engineering**: [dev_10x/README.md](dev_10x/README.md) (`xx-build`, `xx-promote`)
- **Changelog**: [CHANGELOG.md](https://github.com/10x-software/py10x/blob/main/CHANGELOG.md)
- **Security**: [SECURITY.md](https://github.com/10x-software/py10x/blob/main/SECURITY.md)
- **Code of Conduct**: [CODE_OF_CONDUCT.md](https://github.com/10x-software/py10x/blob/main/CODE_OF_CONDUCT.md)
- **Community**: [Discord](https://discord.gg/m7AQSXfFwf)
- **Contact**: py10x@10x-software.org

---
