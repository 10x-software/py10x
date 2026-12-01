import ast
import graphlib
import importlib
import inspect
import sys
import types
from functools import cache
from pathlib import Path

import pytest
import xxcommon.curve
from core_10x.package_refactoring import PackageRefactoring
from core_10x.py_class import PyClass

import xxfin.cxx_rate_curve
import xxfin.cxx_zrc_bootstrap
import xxfin.day_count_convention
import xxfin.ir_compounding
import xxfin.ir_zero_rate_curve
import xxfin.py_rate_curve
import xxfin.rate_curve
import xxfin.zrc_bootstrap

#-- A [py] or [cxx] leg (see use_cxx) reloads, under its flags, every loaded module that branches on them at import
#-- (xxfin.ir_compounding, xxcommon.curve, ...) and every module that imports from one of those, directly or not.
#-- A module binds what it imports when it runs, and a class its trait types when it is defined, so a module left out
#-- would mix the py and cxx twins, e.g. hand py COMPOUNDING members (IRRateMktConventions) to the cxx rate curve.
#-- The test module's own imports from them are rebound as well.
#--
#-- Their namespaces are snapshotted first and put back verbatim on exit rather than re-imported: re-running the
#-- module bodies would resolve against the *current* flags, and this suite runs with use_cxxfin deliberately True
#-- while the modules are bound to the py implementations they imported before the conftest flipped it. Restoring
#-- the snapshot also keeps the original class objects alive for whatever captured them before the leg.
_PACKAGES       = ('xxfin', 'xxcommon')
_NOT_RELOADED   = {'unit_tests', 'testlib', 'manual_tests', 'attic', 'conftest'}     #-- test code: only the test module is rebound
_FLAGS          = {'use_cxxfin', 'use_cxx_curve'}


def _is_type_checking(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == 'TYPE_CHECKING') or (isinstance(test, ast.Attribute) and test.attr == 'TYPE_CHECKING')


@cache
def _import_time_view(path: str) -> tuple:
    """(whether the module branches on a cxx flag at import, its import-time `from m import name as alias` as (m, name, alias))"""
    tree        = ast.parse(Path(path).read_text(), path)
    branches    = False
    imports     = []
    stack       = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.If):
            if _is_type_checking(node.test):
                stack.extend(node.orelse)
                continue

            branches |= any(isinstance(n, ast.Attribute) and n.attr in _FLAGS for n in ast.walk(node.test))
            stack.extend(node.body + node.orelse)

        elif isinstance(node, ast.Try):
            stack.extend(node.body + node.orelse + node.finalbody + [s for handler in node.handlers for s in handler.body])

        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            imports.extend((node.module, alias.name, alias.asname or alias.name) for alias in node.names)

    return branches, tuple(imports)


def _swapped_modules() -> list:
    """The loaded modules a leg reloads, dependencies first"""
    modules = {
        name: module for name, module in list(sys.modules.items())
        if name.partition('.')[0] in _PACKAGES and _NOT_RELOADED.isdisjoint(name.split('.')) and (getattr(module, '__file__', None) or '').endswith('.py')
    }
    #-- `from package import submodule` binds the module object, which a reload keeps
    deps    = {
        name: {m for m, attr, _ in _import_time_view(module.__file__)[1] if m in modules and not isinstance(getattr(modules[m], attr, None), types.ModuleType)}
        for name, module in modules.items()
    }
    swapped = {name for name, module in modules.items() if _import_time_view(module.__file__)[0]}
    while grown := {name for name, d in deps.items() if name not in swapped and d & swapped}:
        swapped |= grown

    return [modules[name] for name in graphlib.TopologicalSorter({name: deps[name] & swapped for name in swapped}).static_order()]


def _forget_resolved_classes():
    #-- a class id or name resolved before a reload or a restore would still give the other class
    PyClass.find_symbol.clear()
    PackageRefactoring.find_class.clear()


def _bind_imports(module: types.ModuleType, swapped_names: set, rebind: bool):
    #-- a module branching on a flag imports one name in each branch, of which one runs: any of them will do
    sources = {}
    for m, name, alias in _import_time_view(module.__file__)[1]:
        value = getattr(sys.modules.get(m), name, sources)
        if value is not sources and not isinstance(value, types.ModuleType):
            sources.setdefault(alias, []).append((m, name, value))

    for alias, candidates in sources.items():
        if all(m not in swapped_names for m, _, _ in candidates):
            continue

        if rebind and len(candidates) == 1:
            setattr(module, alias, candidates[0][2])

        bound = getattr(module, alias)
        assert any(bound is value for _, _, value in candidates), \
            f'{module.__name__}.{alias} is not {" or ".join(f"{m}.{name}" for m, name, _ in candidates)} after the reload: is an import missed?'


@pytest.fixture
def cxx_or_py_rates_curve(use_cxx, cxx_or_py_cxx_rate_curve):
    from xxfin.cxx_rate_curve import RateCurve as CxxRateCurve
    from xxfin.py_rate_curve import RateCurve as PyRateCurve

    assert xxfin.rate_curve.RateCurve is (CxxRateCurve if use_cxx else PyRateCurve)
    assert issubclass(xxfin.rate_curve.RateCurve, xxfin.py_rate_curve.RateCurve)
    yield


@pytest.fixture
def cxx_or_py_zero_rate_curve(use_cxx, cxx_or_py_rates_curve):
    from xxfin import cxx_zrc_bootstrap, py_zrc_bootstrap
    from xxfin.ir_rate_mkt_conventions import IRRateMktConventions

    assert cxx_zrc_bootstrap.compounding_apply is xxfin.ir_compounding.compounding_apply
    assert IRRateMktConventions.trait('compounding').data_type is xxfin.ir_compounding.COMPOUNDING
    assert xxfin.ir_zero_rate_curve.ZeroRateCurve.trait('mkt_conventions').data_type is IRRateMktConventions
    assert xxfin.ir_zero_rate_curve.RateCurve is xxfin.rate_curve.RateCurve
    assert xxfin.ir_zero_rate_curve.solve_swap is (cxx_zrc_bootstrap if use_cxx else py_zrc_bootstrap).solve_swap
    yield


@pytest.fixture
def cxx_or_py_cxx_rate_curve(cxx_or_py_py_rate_curve):
    assert issubclass(xxfin.cxx_rate_curve.RateCurve, xxfin.py_rate_curve.RateCurve)
    yield


@pytest.fixture
def cxx_or_py_py_rate_curve(cxx_or_py_xxcommon_curve, cxx_or_py_day_count_convention, cxx_or_py_ir_compounding):
    assert issubclass(xxfin.py_rate_curve.RateCurve, xxcommon.curve.DateCurve)
    yield


@pytest.fixture
def cxx_or_py_xxcommon_curve(use_cxx):
    from xxcommon.cxx_curve import DateCurve as CxxDateCurve
    from xxcommon.py_curve import DateCurve as PyDateCurve

    assert xxcommon.curve.DateCurve is (CxxDateCurve if use_cxx else PyDateCurve)
    yield


@pytest.fixture
def cxx_or_py_ir_compounding(use_cxx):
    from xxfin.cxx_ir_compounding import COMPOUNDING as CXX_COMPOUNDING
    from xxfin.py_ir_compounding import COMPOUNDING as PY_COMPOUNDING

    assert xxfin.ir_compounding.COMPOUNDING is (CXX_COMPOUNDING if use_cxx else PY_COMPOUNDING)
    yield


@pytest.fixture
def cxx_or_py_day_count_convention(use_cxx):
    from xxfin.cxx_day_count_convention import DAY_COUNT_CONVENTION as CXX_DAY_COUNT_CONVENTION
    from xxfin.py_day_count_convention import DAY_COUNT_CONVENTION as PY_DAY_COUNT_CONVENTION

    assert xxfin.day_count_convention.DAY_COUNT_CONVENTION is (CXX_DAY_COUNT_CONVENTION if use_cxx else PY_DAY_COUNT_CONVENTION)
    yield


@pytest.fixture(params = [False, True], ids = ['py', 'cxx'])
def use_cxx(request):
    from xxcommon.xxcommon_env_vars import XXCommonEnvVars

    from xxfin.xxfin_env_vars import XXFinEnvVars

    swapped             = _swapped_modules()
    swapped_names       = {module.__name__ for module in swapped}
    test_module         = request.module
    saved_flags         = (XXCommonEnvVars.use_cxx_curve, XXFinEnvVars.use_cxxfin)
    saved_namespaces    = [(module, dict(module.__dict__)) for module in (*swapped, test_module)]

    use_cxx = XXCommonEnvVars.use_cxx_curve = XXFinEnvVars.use_cxxfin = request.param
    try:
        for module in swapped:
            importlib.reload(module)

        _forget_resolved_classes()
        _bind_imports(test_module, swapped_names, rebind = True)
        for module in swapped:
            _bind_imports(module, swapped_names, rebind = False)

        #-- a test class's setup_method runs before this fixture unless a module-level autouse fixture requests it: if it
        #-- has (the fresh instance holds what it made), what it made is of the classes this leg replaced
        instance = request.instance
        if instance is not None and vars(instance) and (setup := getattr(instance, 'setup_method', None)) is not None:
            setup(*(request.function,)[:len(inspect.signature(setup).parameters)])

        yield use_cxx

    finally:
        #-- Undo BOTH halves of the swap, or a [cxx] leg silently reconfigures every later test in the same worker:
        #-- the flags are process-global and read at runtime (AADCContext gates its interpolator patch on use_cxx_curve),
        #-- while the reloads leave cxx classes bound in modules whose flags now say py.
        XXCommonEnvVars.use_cxx_curve, XXFinEnvVars.use_cxxfin = saved_flags
        for module, namespace in saved_namespaces:
            module.__dict__.clear()
            module.__dict__.update(namespace)

        _forget_resolved_classes()

        #-- one first imported during the leg is bound to its flags: dropped, so that the next import redoes it
        for module in _swapped_modules():
            if (name := module.__name__) not in swapped_names:
                del sys.modules[name]
                parent, _, child = name.rpartition('.')
                vars(sys.modules[parent]).pop(child, None)
