-- Sample Store: a made-up online store. Every name, order and amount is fake.

DROP TABLE IF EXISTS reviews, returns, order_items, orders, products, customers CASCADE;

CREATE TABLE customers (
    id            serial PRIMARY KEY,
    full_name     text NOT NULL,
    city          text NOT NULL,
    province      char(2) NOT NULL,
    signed_up_on  date NOT NULL,
    segment       text NOT NULL CHECK (segment IN ('New', 'Regular', 'VIP'))
);

CREATE TABLE products (
    id           serial PRIMARY KEY,
    name         text NOT NULL,
    category     text NOT NULL,
    price        numeric(10,2) NOT NULL CHECK (price > 0),
    cost         numeric(10,2) NOT NULL CHECK (cost > 0),
    launched_on  date NOT NULL
);

CREATE TABLE orders (
    id            serial PRIMARY KEY,
    customer_id   int NOT NULL REFERENCES customers(id),
    ordered_at    timestamp NOT NULL,
    channel       text NOT NULL CHECK (channel IN ('Website', 'Mobile app')),
    status        text NOT NULL CHECK (status IN ('Delivered', 'Shipped', 'Cancelled')),
    shipping_fee  numeric(8,2) NOT NULL,
    discount_pct  int NOT NULL DEFAULT 0 CHECK (discount_pct BETWEEN 0 AND 50)
);

CREATE TABLE order_items (
    id          serial PRIMARY KEY,
    order_id    int NOT NULL REFERENCES orders(id),
    product_id  int NOT NULL REFERENCES products(id),
    quantity    int NOT NULL CHECK (quantity > 0),
    unit_price  numeric(10,2) NOT NULL
);

CREATE TABLE returns (
    id             serial PRIMARY KEY,
    order_item_id  int NOT NULL UNIQUE REFERENCES order_items(id),
    returned_on    date NOT NULL,
    reason         text NOT NULL,
    refund_amount  numeric(10,2) NOT NULL
);

CREATE TABLE reviews (
    id           serial PRIMARY KEY,
    product_id   int NOT NULL REFERENCES products(id),
    customer_id  int NOT NULL REFERENCES customers(id),
    rating       int NOT NULL CHECK (rating BETWEEN 1 AND 5),
    reviewed_on  date NOT NULL
);

-- Turns 'Jane Doe' into 'J. D.' so the AI never shows full names.
CREATE OR REPLACE FUNCTION mask_name(full_name text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT string_agg(left(part, 1) || '.', ' ')
    FROM unnest(string_to_array(full_name, ' ')) AS part
$$;

CREATE INDEX ON orders (customer_id);
CREATE INDEX ON orders (ordered_at);
CREATE INDEX ON order_items (order_id);
CREATE INDEX ON order_items (product_id);
CREATE INDEX ON reviews (product_id);
