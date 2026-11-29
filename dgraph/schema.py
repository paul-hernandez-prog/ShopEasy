from connection import client
import pydgraph

schema = """
user_id: string @index(hash) @upsert .
product_id: string @index(hash) @upsert .
category_id: string @index(hash) @upsert .
seller_id: string @index(hash) @upsert .

name: string .

purchased: [uid] @reverse .
in_category: uid @reverse .
sells: [uid] @reverse .

type User {
    user_id
    name
    purchased
}

type Product {
    product_id
    name
    in_category
}

type Category {
    category_id
    name
}

type Seller {
    seller_id
    name
    sells
}
"""

client.alter(pydgraph.Operation(schema=schema))

print("Schema created successfully")