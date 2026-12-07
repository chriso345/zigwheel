import array

import hello_zig as z
import pytest


def test_scalars():
    assert z.add(2, 3) == 5
    assert z.fib(50) == 12586269025
    assert z.is_prime(1_000_000_007) is True
    assert z.is_prime(1_000_000_008) is False


def test_buffers():
    assert z.dot([1, 2, 3], (4, 5, 6)) == 32.0
    a = array.array("d", [1, 2, 3])
    z.scale_in_place(a, 2.0)
    assert list(a) == [2.0, 4.0, 6.0]  # mutated in place, zero-copy
    assert z.mean(a) == 4.0
    assert z.minmax(a) == (2.0, 6.0)


def test_strings():
    assert z.greet("Py").startswith("Hello, Py!")


def test_errors():
    with pytest.raises(TypeError):
        z.scale_in_place([1.0], 2.0)  # list is not writable
    with pytest.raises(TypeError):
        z.dot(array.array("i", [1]), [1.0])  # wrong element type
    with pytest.raises(TypeError):
        z.add(1)  # wrong arity
