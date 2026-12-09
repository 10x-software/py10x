import importlib
import inspect
import types

import pytest
import xxcommon.curve
from core_10x.package_refactoring import PackageRefactoring
from core_10x.py_class import PyClass

import xxfin.ccy_forward
import xxfin.cxx_rate_curve
import xxfin.cxx_zrc_bootstrap
import xxfin.day_count_convention
import xxfin.fin_instrument
import xxfin.fx_forward_curve
import xxfin.fx_forward_curve_mas
import xxfin.fx_mkt_conventions
import xxfin.fx_rate
import xxfin.fx_spot_fwd_quotable
import xxfin.ir_cash_deposit_quotable
import xxfin.ir_compounding
import xxfin.ir_rate_mkt_conventions
import xxfin.ir_swap_quotable
import xxfin.ir_zero_rate_curve
import xxfin.ir_zero_rate_curve_mas
import xxfin.ir_zero_rate_curve_ql
import xxfin.py_rate_curve
import xxfin.ql_adapter
import xxfin.rate_curve
import xxfin.std_disc_curve
import xxfin.zrc_bootstrap

#-- Each cxx_or_py_* fixture reloads, under use_cxx's flags, the modules that bind the py or cxx twins (COMPOUNDING,
#-- DAY_COUNT_CONVENTION, DateCurve, ...) at import, after the fixtures of the modules they import from: a module binds
#-- what it imports when it runs, and a class its trait types when it is defined, so one left out mixes the twins, e.g.
#-- IRRateMktConventions handing py COMPOUNDING members to the cxx rate curve. A test requests the fixture of the
#-- highest layer it uses.
#--
#-- The namespaces are snapshotted before the reload and put back verbatim on exit (see use_cxx) rather than re-imported:
#-- re-running the module bodies would resolve against the *current* flags, and this suite runs with use_cxxfin
#-- deliberately True while the modules are bound to the py implementations they imported before the conftest flipped
#-- it. Restoring the snapshot also keeps the original class objects alive for whatever captured them before the leg.
_SNAPSHOTS = pytest.StashKey[dict]()


def _reload(request, *modules: types.ModuleType):
    snapshots = request.node.stash[_SNAPSHOTS]
    for module in modules:
        snapshots.setdefault(module, dict(vars(module)))
        importlib.reload(module)


def _forget_resolved_classes():
    #-- a class id or name resolved before a reload or a restore would still give the other class
    PyClass.find_symbol.clear()
    PackageRefactoring.find_class.clear()


@pytest.hookimpl(tryfirst = True)
def pytest_runtest_call(item):
    #-- After every fixture, so after every reload: the test module's imports from the reloaded modules, and whatever
    #-- the test class's setup_method made (pytest runs it before the fixtures it requests), are of the replaced classes.
    snapshots = item.stash.get(_SNAPSHOTS, None)
    if not snapshots or len(snapshots) == 1:    #-- not a use_cxx test, or nothing reloaded but the test module's snapshot
        return

    test_module = item.module

    replaced = {
        id(old): new
        for module, namespace in snapshots.items() if module is not test_module
        for name, old in namespace.items() if isinstance(old, (type, types.FunctionType)) and (new := vars(module).get(name, old)) is not old
    }
    for name, value in list(vars(test_module).items()):
        if (new := replaced.get(id(value))) is not None:
            setattr(test_module, name, new)

    _forget_resolved_classes()
    if (setup := getattr(item.instance, 'setup_method', None)) is not None:
        setup(*(item.function,)[:len(inspect.signature(setup).parameters)])


@pytest.fixture
def cxx_or_py_fin_instrument(request, cxx_or_py_fx_forward_curve):
    _reload(request, xxfin.std_disc_curve, xxfin.fin_instrument, xxfin.ccy_forward)
    assert xxfin.std_disc_curve.ZeroRateCurve is xxfin.ir_zero_rate_curve.ZeroRateCurve
    assert xxfin.fin_instrument.StdDiscCurve is xxfin.std_disc_curve.StdDiscCurve
    assert xxfin.fin_instrument.ZeroRateCurve is xxfin.ir_zero_rate_curve.ZeroRateCurve
    yield


@pytest.fixture
def cxx_or_py_fx_forward_curve(request, cxx_or_py_zero_rate_curve):
    _reload(request, xxfin.fx_forward_curve_mas, xxfin.fx_forward_curve, xxfin.fx_rate)
    assert xxfin.fx_forward_curve.ZeroRateCurve is xxfin.ir_zero_rate_curve.ZeroRateCurve
    yield


@pytest.fixture
def cxx_or_py_zero_rate_curve(request, use_cxx, cxx_or_py_quotables):
    _reload(
        request,
        xxfin.cxx_zrc_bootstrap, xxfin.zrc_bootstrap, xxfin.ir_zero_rate_curve_mas, xxfin.ir_zero_rate_curve,
        xxfin.ql_adapter, xxfin.ir_zero_rate_curve_ql,
    )
    from xxfin import cxx_zrc_bootstrap, py_zrc_bootstrap

    assert cxx_zrc_bootstrap.compounding_apply is xxfin.ir_compounding.compounding_apply
    assert xxfin.ir_zero_rate_curve.ZeroRateCurve.trait('mkt_conventions').data_type is xxfin.ir_rate_mkt_conventions.IRRateMktConventions
    assert xxfin.ir_zero_rate_curve.RateCurve is xxfin.rate_curve.RateCurve
    assert xxfin.ir_zero_rate_curve.solve_swap is (cxx_zrc_bootstrap if use_cxx else py_zrc_bootstrap).solve_swap
    yield


@pytest.fixture
def cxx_or_py_quotables(request, cxx_or_py_mkt_conventions, cxx_or_py_rates_curve):
    _reload(request, xxfin.ir_cash_deposit_quotable, xxfin.ir_swap_quotable, xxfin.fx_spot_fwd_quotable)
    assert xxfin.ir_swap_quotable.IRRateMktConventions is xxfin.ir_rate_mkt_conventions.IRRateMktConventions
    yield


@pytest.fixture
def cxx_or_py_mkt_conventions(request, cxx_or_py_day_count_convention, cxx_or_py_ir_compounding):
    _reload(request, xxfin.ir_rate_mkt_conventions, xxfin.fx_mkt_conventions)
    assert xxfin.ir_rate_mkt_conventions.IRRateMktConventions.trait('compounding').data_type is xxfin.ir_compounding.COMPOUNDING
    yield


@pytest.fixture
def cxx_or_py_rates_curve(request, use_cxx, cxx_or_py_cxx_rate_curve):
    _reload(request, xxfin.rate_curve)
    from xxfin.cxx_rate_curve import RateCurve as CxxRateCurve
    from xxfin.py_rate_curve import RateCurve as PyRateCurve

    assert xxfin.rate_curve.RateCurve is (CxxRateCurve if use_cxx else PyRateCurve)
    assert issubclass(xxfin.rate_curve.RateCurve, xxfin.py_rate_curve.RateCurve)
    yield


@pytest.fixture
def cxx_or_py_cxx_rate_curve(request, cxx_or_py_py_rate_curve):
    _reload(request, xxfin.cxx_rate_curve)
    yield


@pytest.fixture
def cxx_or_py_py_rate_curve(request, cxx_or_py_xxcommon_curve, cxx_or_py_day_count_convention, cxx_or_py_ir_compounding):
    _reload(request, xxfin.py_rate_curve)
    assert issubclass(xxfin.py_rate_curve.RateCurve, xxcommon.curve.DateCurve)
    yield


@pytest.fixture
def cxx_or_py_xxcommon_curve(request, use_cxx):
    _reload(request, xxcommon.curve)
    from xxcommon.cxx_curve import DateCurve as CxxDateCurve
    from xxcommon.py_curve import DateCurve as PyDateCurve

    assert xxcommon.curve.DateCurve is (CxxDateCurve if use_cxx else PyDateCurve)
    yield


@pytest.fixture
def cxx_or_py_ir_compounding(request, use_cxx):
    _reload(request, xxfin.ir_compounding)
    from xxfin.cxx_ir_compounding import COMPOUNDING as CXX_COMPOUNDING
    from xxfin.py_ir_compounding import COMPOUNDING as PY_COMPOUNDING

    assert xxfin.ir_compounding.COMPOUNDING is (CXX_COMPOUNDING if use_cxx else PY_COMPOUNDING)
    yield


@pytest.fixture
def cxx_or_py_day_count_convention(request, use_cxx):
    _reload(request, xxfin.day_count_convention)
    from xxfin.cxx_day_count_convention import DAY_COUNT_CONVENTION as CXX_DAY_COUNT_CONVENTION
    from xxfin.py_day_count_convention import DAY_COUNT_CONVENTION as PY_DAY_COUNT_CONVENTION

    assert xxfin.day_count_convention.DAY_COUNT_CONVENTION is (CXX_DAY_COUNT_CONVENTION if use_cxx else PY_DAY_COUNT_CONVENTION)
    yield


@pytest.fixture(params = [False, True], ids = ['py', 'cxx'])
def use_cxx(request):
    from xxcommon.xxcommon_env_vars import XXCommonEnvVars

    from xxfin.xxfin_env_vars import XXFinEnvVars

    saved_flags                     = (XXCommonEnvVars.use_cxx_curve, XXFinEnvVars.use_cxxfin)
    snapshots                       = {request.module: dict(vars(request.module))}
    request.node.stash[_SNAPSHOTS]  = snapshots

    use_cxx = XXCommonEnvVars.use_cxx_curve = XXFinEnvVars.use_cxxfin = request.param
    try:
        yield use_cxx
    finally:
        #-- Undo BOTH halves of the swap, or a [cxx] leg silently reconfigures every later test in the same worker:
        #-- the flags are process-global and read at runtime (AADCContext gates its interpolator patch on use_cxx_curve),
        #-- while the reloads leave cxx classes bound in modules whose flags now say py. This lives here, not in each
        #-- fixture, because use_cxx is the root dependency and so tears down last -- after every reload.
        XXCommonEnvVars.use_cxx_curve, XXFinEnvVars.use_cxxfin = saved_flags
        for module, namespace in snapshots.items():
            module.__dict__.clear()
            module.__dict__.update(namespace)

        _forget_resolved_classes()
