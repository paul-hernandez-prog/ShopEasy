from users import login
from products import update_price, get_product
from orders import get_orders, get_order_details

buyer = login("buyer@example.com", "Demo1234")
seller = login("seller@example.com", "Demo1234")

orders = get_orders(buyer)
order_id = orders[0]["_id"]

print("Original order:")
print(get_order_details(buyer, order_id))

update_price(seller, "product-101", 18500)

print("\nCurrent product price:")
print(get_product("product-101")["price"])

print("\nOrder after price update:")
print(get_order_details(buyer, order_id))