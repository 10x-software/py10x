from __future__ import annotations

import pytest
from core_10x.exec_control import GRAPH_OFF, GRAPH_ON, GraphDeps
from core_10x.rc import RC
from core_10x.trait_definition import RT, T
from core_10x.trait_method_error import TraitMethodError
from core_10x.traitable import Traitable
from py10x_kernel import BTraitableProcessor


class TestGraphDeps:
    class QuoteBase(Traitable):
        """Shared base class — target_class accepts this to cover all subclasses."""

        symbol: str     = RT(T.ID)
        price: float    = RT()

    class Quote(QuoteBase):
        pass

    class Portfolio(Traitable):
        name: str       = RT(T.ID)
        q1_symbol: str  = RT()
        q2_symbol: str  = RT()
        value: float    = RT()

        def value_get(self) -> float:
            # TestGraphDeps is resolved at call time from the module globals.
            quote_cls = TestGraphDeps.Quote
            return quote_cls(symbol = self.q1_symbol).price + quote_cls(symbol = self.q2_symbol).price

    #------------------------------------------------------------------
    # Fixtures
    #------------------------------------------------------------------

    @pytest.fixture
    def gp(self):
        """GRAPH_ON processor, active for the duration of each test."""
        with GRAPH_ON():
            yield

    @pytest.fixture
    def portfolio(self, gp):
        """Portfolio primed with AAPL=100 and MSFT=200.

        Returns pf only — q1/q2 are discoverable via GraphDeps.deps().
        pf.value is intentionally NOT pre-computed; each test primes
        the graph itself.
        """
        q1              = TestGraphDeps.Quote(symbol = 'AAPL')
        q2              = TestGraphDeps.Quote(symbol = 'MSFT')
        q1.price        = 100.0
        q2.price        = 200.0
        pf              = TestGraphDeps.Portfolio(name = 'tech')
        pf.q1_symbol    = 'AAPL'
        pf.q2_symbol    = 'MSFT'
        yield

    #------------------------------------------------------------------
    # Tests
    #------------------------------------------------------------------

    def test_discovers_dependencies(self, gp, portfolio):
        """GraphDeps finds exactly the two Quote nodes that feed portfolio.value."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0  # prime the graph

        results = list(GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)}).deps())

        assert len(results) == 2
        price_trait = self.Quote.T.price.trait
        for cls, obj, trait, value in results:
            assert cls is self.Quote
            assert isinstance(obj, self.Quote)
            assert trait is price_trait
            assert isinstance(value, float)

        by_symbol = {obj.symbol: value for _, obj, _, value in results}
        assert by_symbol == {'AAPL': 100.0, 'MSFT': 200.0}

    def test_empty_without_graph(self, portfolio):
        """A GRAPH_OFF processor has no node cache — deps() is always empty."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        with GRAPH_OFF() as gp_off:
            gd = GraphDeps(gp_off, pf.T.value, {self.Quote: ('price',)})
            assert list(gd.deps()) == []

    def test_deps_trait_names_flag(self, gp, portfolio):
        """deps(trait_names=True) yields string names; all other elements still valid."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd      = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        results = list(gd.deps(trait_names = True))

        assert len(results) == 2
        for cls, obj, trait_name, value in results:
            assert cls is self.Quote
            assert isinstance(obj, self.Quote)
            assert trait_name == 'price'
            assert isinstance(value, float)

    def test_deps_ids_flag(self, gp, portfolio):
        """deps(objects=False) yields raw IDs; all other elements still valid."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd          = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        price_trait = self.Quote.T.price.trait
        results     = list(gd.deps(objects = False))

        assert len(results) == 2
        for cls, obj_id, trait, value in results:
            assert cls is self.Quote
            assert not isinstance(obj_id, self.Quote)
            assert trait is price_trait
            assert isinstance(value, float)

    def test_wrong_target_class(self, gp, portfolio):
        """No results when target_class has no successor nodes under portfolio.value."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Portfolio: ('value',)})
        assert list(gd.deps()) == []

    def test_wrong_trait_name(self, gp, portfolio):
        """No results when the trait name does not exist on the target class."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('nonexistent_trait',)})
        assert list(gd.deps()) == []

    def test_zero_trait_names(self, gp, portfolio):
        """No trait names → C++ short-circuits immediately, returning empty."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ()})
        assert list(gd.deps()) == []

    def test_perturb(self, gp, portfolio):
        """perturb() overwrites a cached node; trait and id come from deps() itself."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        for cls, obj, trait, val in gd.deps():
            assert cls is self.Quote
            assert isinstance(obj, self.Quote)
            assert trait is self.Quote.T.price.trait
            assert isinstance(val, float)
            if obj.symbol == 'AAPL':
                gd.perturb(cls, obj.id(), trait, 150.0)

        assert self.Quote(symbol = 'AAPL').price == 150.0
        assert pf.value == 350.0  # 150 + 200

    def test_perturb_value(self, gp, portfolio):
        """perturb_value() convenience wrapper; obj comes from deps()."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        for cls, obj, trait, val in gd.deps():
            assert cls is self.Quote
            assert isinstance(obj, self.Quote)
            assert trait is self.Quote.T.price.trait
            assert isinstance(val, float)
            if obj.symbol == 'MSFT':
                gd.perturb_value(obj, 'price', 250.0)

        assert self.Quote(symbol = 'MSFT').price == 250.0
        assert pf.value == 350.0  # 100 + 250

    def test_base_class_as_target(self, gp, portfolio):
        """target_class accepts a base class and matches all subclasses."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd      = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.QuoteBase: ('price',)})
        results = list(gd.deps())

        assert len(results) == 2
        by_symbol = {obj.symbol: value for _, obj, _, value in results}
        assert by_symbol == {'AAPL': 100.0, 'MSFT': 200.0}

    def test_perturb_optimized_path(self, gp, portfolio):
        """deps(objects=False) yields raw IDs; perturb() accepts them directly without constructing instances."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        for cls, obj_id, trait, val in gd.deps(objects = False):
            assert not isinstance(obj_id, self.Quote)  # no instance constructed
            gd.perturb(cls, obj_id, trait, val * 2.0)

        assert pf.value == 600.0  # 200 + 400

    def test_perturb_bypasses_setter(self, gp, portfolio):
        """perturb() writes directly into the cache; a custom price_set is never called."""
        setter_called = []

        class QuoteWithSetter(Traitable):
            symbol: str     = RT(T.ID)
            price: float    = RT()
            computed: float = RT()

            def computed_get(self) -> float:
                return QuoteWithSetter(symbol = self.symbol).price

            def price_set(self, trait, value: float) -> RC:
                setter_called.append(value)
                return self.raw_set_trait_value(trait, value)

        with GRAPH_ON() as gp2:
            q       = QuoteWithSetter(symbol = 'X')
            q.price = 10.0  # triggers setter — expected
            _       = q.computed  # prime graph
            setter_called.clear()

            gd = GraphDeps(gp2, q.T.computed, {QuoteWithSetter: ('price',)})
            for cls, obj_id, trait, _val in gd.deps(objects = False):
                gd.perturb(cls, obj_id, trait, 20.0)

            assert setter_called == []  # setter was NOT called by perturb
            assert q.computed == 20.0  # but value is updated

    def test_deps_objects_true_with_set_value(self, gp, portfolio):
        """deps(objects=True, trait_names=True) + set_value() is the simplified update path."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        gd = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        for _cls, obj, trait_name, val in gd.deps(trait_names = True):
            obj.set_value(trait_name, val * 2.0)

        assert pf.value == 600.0  # 200 + 400

    def test_reflects_price_update(self, gp, portfolio):
        """After a normal price change, GraphDeps reports the updated cached value."""
        pf = self.Portfolio.existing_instance(name = 'tech')
        assert pf.value == 300.0

        self.Quote(symbol = 'AAPL').price = 110.0
        assert pf.value == 310.0  # graph re-evaluated

        gd          = GraphDeps(BTraitableProcessor.current(), pf.T.value, {self.Quote: ('price',)})
        price_trait = self.Quote.T.price.trait
        results     = list(gd.deps())

        assert len(results) == 2
        for cls, obj, trait, value in results:
            assert cls is self.Quote
            assert isinstance(obj, self.Quote)
            assert trait is price_trait
            assert isinstance(value, float)

        by_symbol = {obj.symbol: value for _, obj, _, value in results}
        assert by_symbol == {'AAPL': 110.0, 'MSFT': 200.0}

    def test_stale_deps_after_conditional_getter(self, gp):
        """When a getter's dependencies change, old reverse edges must be removed."""

        class X(Traitable):
            use_a: bool = RT()
            a: int      = RT()
            b: int      = RT()
            result: int = RT()

            def result_get(self):
                return self.a if self.use_a else self.b

        x = X(use_a = True, a = 1, b = 2)
        assert x.result == 1
        deps = {name for _, _, name, _ in GraphDeps(BTraitableProcessor.current(), x.T.result, {X: ('a', 'b')}).deps(trait_names = True)}
        assert deps == {'a'}, deps

        x.use_a = False
        assert x.result == 2
        deps = {name for _, _, name, _ in GraphDeps(BTraitableProcessor.current(), x.T.result, {X: ('a', 'b')}).deps(trait_names = True)}
        assert deps == {'b'}, deps

    def test_stale_deps_after_raising_getter(self, gp):
        """When a getter raises on a re-evaluation, old reverse edges must be removed too."""

        class X(Traitable):
            broken: bool    = RT(False)
            a: int          = RT()
            result: int     = RT()

            def result_get(self):
                if self.broken:
                    raise ValueError('broken')

                return self.a

        x = X(a = 1)
        assert x.result == 1
        deps = {name for _, _, name, _ in GraphDeps(BTraitableProcessor.current(), x.T.result, {X: ('a',)}).deps(trait_names = True)}
        assert deps == {'a'}, deps

        x.broken = True
        with pytest.raises(TraitMethodError, match = 'broken'):
            _ = x.result

        deps = {name for _, _, name, _ in GraphDeps(BTraitableProcessor.current(), x.T.result, {X: ('a',)}).deps(trait_names = True)}
        assert deps == set(), deps
