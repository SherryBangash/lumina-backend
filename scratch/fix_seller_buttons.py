import os

file_path = r'f:\pro\frontend\src\app\(dashboard)\seller\orders\page.tsx'

with open(file_path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Line 511 (index 510)
# const canShip = ['pending', 'confirmed', 'packed', 'partially_shipped'].includes(item.status);
# const canMarkDelivered = ['shipped', 'partially_shipped'].includes(item.status);

new_logic = """                                          const canShip = ['pending', 'confirmed', 'packed', 'partially_shipped'].includes(item.status);
                                          const isShipped = ['shipped', 'partially_shipped'].includes(item.status);
                                          const canMarkDelivered = isShipped;
"""

new_buttons = """                                          return (
                                            <div className="flex gap-2">
                                              <Button 
                                                size="sm" 
                                                variant={canShip ? "default" : "outline"}
                                                className={cn(
                                                  "h-10 text-[10px] font-black rounded-2xl gap-1.5 transition-all",
                                                  canShip 
                                                    ? "bg-navy-bg text-white hover:bg-primary-700" 
                                                    : "bg-gray-50 text-gray-300 border-gray-100 opacity-50"
                                                )}
                                                disabled={updating || !canShip}
                                                onClick={() => {
                                                  setItemToShip({ ...item, order_id: selectedOrder.id });
                                                  setShipModalOpen(true);
                                                }}
                                              >
                                                <Truck size={14} /> SHIP
                                              </Button>
                                              
                                              <Button 
                                                size="sm" 
                                                variant={canMarkDelivered ? "default" : "outline"}
                                                className={cn(
                                                  "h-10 text-[10px] font-black rounded-2xl gap-1.5 transition-all",
                                                  canMarkDelivered 
                                                    ? "bg-emerald-600 text-white hover:bg-emerald-700" 
                                                    : "bg-white text-gray-300 border-gray-100 opacity-40"
                                                )}
                                                disabled={updating || !canMarkDelivered}
                                                onClick={() => handleItemStatusUpdate(item.id, 'delivered')}
                                              >
                                                <CheckCircle2 size={14} /> DELIVERED
                                              </Button>
                                            </div>
                                          );
"""

# Replace lines 511-512 (index 510-511)
# Replace lines 513-536 (index 512-535)

new_lines = lines[:510] + [new_logic] + [new_buttons] + lines[537:]

with open(file_path, 'w', encoding='utf-8') as f:
    f.writelines(new_lines)

print("Replacement successful")
