// Pure thin wiring composition root — zero business logic or hidden file-scope mutable globals!
#include "cellbridge/CellBridgeService.hpp"
#include "cellbridge/PinMap.hpp"

namespace cellbridge {

void initDefaultRegistry(ProtocolRegistry& registry) noexcept {
    ProtocolRegistry::registerDefaultProtocols(registry);
}

}  // namespace cellbridge

#ifndef CELLBRIDGE_LIB_ONLY
int main() {
    cellbridge::ProtocolRegistry registry{};
    cellbridge::initDefaultRegistry(registry);
    return registry.count() == 9U ? 0 : 1;
}
#endif
