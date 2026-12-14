from core_10x.exec_control import GRAPH_ON
from core_10x.trait_method_error import TraitMethodError
from core_10x.traitable import RT, T, Traitable


class Input(Traitable):
    name: str   = RT(T.ID)
    value: int  = RT(1)


class Calc(Traitable):
    name: str       = RT(T.ID)
    broken: bool    = RT(False)
    result: int     = RT()

    def result_get(self) -> int:
        if self.broken:
            raise ValueError('broken')

        return Input(name = 'a').value


if __name__ == '__main__':
    from core_10x.manual_tests.raising_getter_leaves_dangling_parent_bug import Calc

    with GRAPH_ON():
        calc = Calc(name = 'c')
        assert calc.result == 1     #-- c.result has children c.broken and a.value; each has c.result as a parent

        calc.broken = True          #-- c.result is invalid
        try:
            print(calc.result)      #-- the getter raises: before the fix a.value kept c.result as a parent, while c.result no longer had a.value as a child
        except TraitMethodError:
            print('the getter raised')

    #-- the scope ended: before the fix, if the nodes of c were deleted first, a.value unlinked from the deleted c.result (an access violation)
    print('the scope ended: no crash')
