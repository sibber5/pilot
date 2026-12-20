#include "sample.hpp"

struct Opts {
    int count;
};

void helper_cpp() {}

void with_brace_default(Opts o = Opts{42}) {
    if (o.count > 0) {
        helper_cpp();
    }
}
