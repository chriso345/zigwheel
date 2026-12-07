"""
uv run tests/script_hello_zig.py
"""

import array

import hello_zig as z


def main():
    print("Scalars:")
    print(z.add(2, 3))
    print(z.dot([1, 2, 3], (4, 5, 6)))
    print(z.fib(50))
    print(z.is_prime(1_000_000_007))
    print(z.is_prime(1_000_000_008))

    print("\nBuffers:")
    a = array.array("d", [1, 2, 3])
    z.scale_in_place(a, 2.0)
    print(a)
    print(z.mean(a))
    print(z.minmax(a))

    print("\nStrings:")
    print(z.greet("Py"))


if __name__ == "__main__":
    main()
