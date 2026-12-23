if __name__ == '__main__':
    import contextlib
    from core_10x.exec_control import GRAPH_ON
    from core_10x.traitable import Traitable, T, RT

    class Notebook(Traitable):
        lines: list = RT(T.STICKY)

        def lines_get(self) -> list:
            return []

    def test(graph: bool):
        context = GRAPH_ON() if graph else contextlib.nullcontext()
        with context:
            nb = Notebook()
            nb.lines.append('a')        #-- (1)
            assert nb.lines == ['a']    #-- (2)

            with GRAPH_ON():
                assert nb.lines == ['a']    #-- (3) fails: []

    test(graph = False)
    print('passes off graph')

    test(graph = True)
    print('passes on graph')
