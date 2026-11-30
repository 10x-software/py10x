#include "debug.h"

#include <cstdlib>
#include <cpptrace/cpptrace.hpp>

std::string current_stacktrace()
{
    if (std::getenv("XX_DISABLE_STACKTRACE"))
        return "(stacktrace disabled: XX_DISABLE_STACKTRACE)";

    return cpptrace::generate_trace(1).to_string();   //-- skip this frame
}
