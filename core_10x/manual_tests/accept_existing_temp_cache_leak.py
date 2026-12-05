"""
Kernel bug: BTraitableProcessor::accept_existing (cxx10x/core_10x/btraitable_processor.cpp), found-in-cache branch, makes the temp object's
TID valid (set_id_value) without removing its temp object cache (XCache::m_tmp_data, keyed by the TID's ADDRESS); the store branch and
share_object both call remove_temp_object_cache first. ~BTraitable then sees a valid TID and doesn't remove it either. So every
existing_instance() of an object already in the cache leaks a temp ObjectCache, and a later temp object at the same address inherits its
trait values: below, the lookup of 'Z' picks up b = 'Y' from an earlier 'X Y' lookup, makes the ID 'Z Y', and the existing Mkt('Z') is not
found. Seen in xx-fin-domain as CmMonthlyFutureConventions('WTI NYMEX') looked up as 'WTI NYMEX PLATTS', intermittently (address reuse).
Fix: cache->remove_temp_object_cache(obj->tid()) before obj->set_id_value(id_value) in that branch.

    python -m core_10x.manual_tests.accept_existing_temp_cache_leak
"""
from core_10x.environment_variables import EnvVars
from core_10x.traitable import RC, T, Traitable


class Mkt(Traitable):
    name: str   = T(T.ID)
    a: str      = T(T.ID_LIKE)
    b: str      = T(T.ID_LIKE)      ## optional: unset on a fresh object unless the name has it

    def name_get(self) -> str:
        return ' '.join(v for v in (self.a, self.b) if v)

    def name_set(self, trait, name: str) -> RC:     ## sets b only if the name has it (setting b = '' always hides the bug: 0 misses)
        a, *b   = name.split(' ')
        rc      = self.raw_set_value('a', a)
        return self.raw_set_value('b', b[0]) if rc and b else rc


def run():
    EnvVars.main_ts_store_uri   = 'duckdb://localhost/accept_existing_temp_cache_leak'      ## in memory; only asked about 'Z Y'
    _alive                      = Mkt(name = 'X Y'), Mkt(name = 'Z')        ## kept referenced: both stay in the cache (nothing is saved)
    n, missed                   = 1000, 0
    for _ in range(n):
        assert Mkt.existing_instance(name = 'X Y') is not None                ## found in the cache: leaks its temp object cache (a, b = X, Y)
        missed += Mkt.existing_instance(name = 'Z', _throw = False) is None   ## a temp object at that address starts with b = 'Y': 'Z Y'
    print(f'the existing Mkt("Z") was not found in {missed} of {n} lookups (expected 0)')
    assert not missed, 'accept_existing leaks temp object caches (see the docstring)'


if __name__ == '__main__':
    from core_10x.manual_tests.accept_existing_temp_cache_leak import run     ## Mkt with a stable class id (not __main__.Mkt)

    run()
