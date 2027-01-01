\set ON_ERROR_STOP on
-- Run once in an empty, dedicated demo database as the bootstrap owner.
\getenv pass QC_PASSWORD
BEGIN;
CREATE ROLE qc_reader LOGIN PASSWORD :'pass' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
ALTER ROLE qc_reader SET default_transaction_read_only=on;
ALTER ROLE qc_reader SET statement_timeout='10s';
ALTER ROLE qc_reader SET search_path=pg_catalog,analytics;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SELECT format('REVOKE TEMP, CREATE ON DATABASE %I FROM PUBLIC',current_database()) \gexec
CREATE SCHEMA raw;
CREATE SCHEMA analytics;
CREATE TABLE raw.regions AS SELECT row_number() over() id, v region FROM unnest(ARRAY['North','South','East','West']) v;
CREATE TABLE raw.categories AS SELECT row_number() over() id, v category FROM unnest(ARRAY['Electronics','Home','Apparel','Outdoors','Accessories']) v;
CREATE TABLE raw.products AS SELECT i id, (i-1)%5+1 category_id, v product, 1800+(i*3473)%19700 cents
FROM unnest(ARRAY['Studio headphones','Linen blanket','Cloud hoodie','Trail pack','Day tote','Pocket speaker','Arc lamp','Merino tee','Hike bottle','Leather wallet','Quiet keyboard','Ceramic set','Field jacket','Camp chair','Travel pouch']) WITH ORDINALITY a(v,i);
CREATE TABLE raw.customers AS SELECT i id,1+i%4 region_id,
CASE WHEN i%31=0 THEN NULL ELSE (ARRAY['Consumer','Business','Member'])[1+i%3] END segment,'user'||i||'@example.invalid' email FROM generate_series(1,6000)i;
-- Fixed seeds, one line per order. More customers and stronger seasonal demand in later months.
SELECT setseed(0.42);
CREATE TABLE raw.orders AS SELECT row_number() over() id,m,(date '2024-01-01'+make_interval(months=>m,days=>floor(random()*28)::int))::date AS order_day,
1+floor(random()*6000)::int customer_id FROM generate_series(0,35)m
CROSS JOIN LATERAL generate_series(1,4050+73*m+CASE WHEN m=35 THEN 1800 ELSE 0 END+(ARRAY[100,210,-350,320,-190,480,60,690,-210,460,1090,790])[m%12+1]) i;
CREATE TABLE raw.items AS SELECT id order_id, 1+floor(random()*15)::int product_id,1+floor(random()*3)::int qty FROM raw.orders;
CREATE TABLE raw.campaigns AS SELECT m AS month_number,
CASE WHEN m=35 THEN 'Clearance' WHEN m%12=10 THEN 'Holiday' WHEN m%12=5 THEN 'Summer' ELSE 'Standard' END campaign,
CASE WHEN m=35 THEN 42 WHEN m%12=10 THEN 16 WHEN m%12=5 THEN 12 ELSE 2 END discount_pct
FROM generate_series(0,35)m;
CREATE TABLE raw.payments AS SELECT i.order_id,i.qty*p.cents list_price,
round(i.qty*p.cents*(100-c.discount_pct)/100.0)::bigint amount,
round(i.qty*p.cents*0.51)::bigint + i.qty*350 AS cost
FROM raw.items i JOIN raw.products p ON i.product_id=p.id JOIN raw.orders o ON o.id=i.order_id JOIN raw.campaigns c ON c.month_number=o.m;
ALTER TABLE raw.regions ADD PRIMARY KEY(id);
ALTER TABLE raw.customers ADD PRIMARY KEY(id);
ALTER TABLE raw.categories ADD PRIMARY KEY(id);
ALTER TABLE raw.products ADD PRIMARY KEY(id);
ALTER TABLE raw.orders ADD PRIMARY KEY(id);
ALTER TABLE raw.orders ADD FOREIGN KEY(customer_id) REFERENCES raw.customers;
ALTER TABLE raw.customers ADD FOREIGN KEY(region_id) REFERENCES raw.regions;
ALTER TABLE raw.items ADD FOREIGN KEY(order_id) REFERENCES raw.orders;
ALTER TABLE raw.items ADD FOREIGN KEY(product_id) REFERENCES raw.products;
ALTER TABLE raw.payments ADD FOREIGN KEY(order_id) REFERENCES raw.orders;
ALTER TABLE raw.products ADD FOREIGN KEY(category_id) REFERENCES raw.categories;
CREATE TABLE raw.returns AS SELECT id order_id FROM raw.orders WHERE id%17=0;
ALTER TABLE raw.returns ADD FOREIGN KEY(order_id) REFERENCES raw.orders;
CREATE MATERIALIZED VIEW analytics.sales AS
SELECT o.m, r.region,c.category,p.product,coalesce(b.segment,'Unknown') segment,cam.campaign,
sum(CASE WHEN t.order_id IS NULL THEN a.amount ELSE 0 END)::bigint revenue,
count(*) FILTER(WHERE t.order_id IS NULL) orders,
coalesce(sum(i.qty) FILTER(WHERE t.order_id IS NULL),0)::bigint units,
coalesce(sum(a.list_price-a.amount) FILTER(WHERE t.order_id IS NULL),0)::bigint discount,
coalesce(sum(a.cost) FILTER(WHERE t.order_id IS NULL),0)::bigint cost,
coalesce(sum(a.amount-a.cost) FILTER(WHERE t.order_id IS NULL),0)::bigint profit,
count(t.order_id) returns
FROM raw.orders o JOIN raw.customers b ON b.id=o.customer_id JOIN raw.regions r ON r.id=b.region_id
JOIN raw.items i ON i.order_id=o.id JOIN raw.products p ON p.id=i.product_id JOIN raw.categories c ON c.id=p.category_id
JOIN raw.payments a ON a.order_id=o.id LEFT JOIN raw.returns t ON t.order_id=o.id JOIN raw.campaigns cam ON cam.month_number=o.m GROUP BY 1,2,3,4,5,6;
CREATE TABLE raw.plans(id serial, name text, fee int);
INSERT INTO raw.plans(name,fee) VALUES ('Starter',1900),('Team',5900),('Scale',14900);
ALTER TABLE raw.plans ADD PRIMARY KEY(id);
CREATE TABLE raw.subscriptions AS SELECT i account_id, 1+(i/36)%3 plan_id, (i%36) started, (i/108)%4+1 region_id,
CASE WHEN i%7=0 THEN i%36+5 WHEN i%36<32 AND i%9=1 THEN 32 END ended FROM generate_series(1,36000)i;
ALTER TABLE raw.subscriptions ADD FOREIGN KEY(plan_id) REFERENCES raw.plans;
ALTER TABLE raw.subscriptions ADD FOREIGN KEY(region_id) REFERENCES raw.regions;
CREATE MATERIALIZED VIEW analytics.saas AS
SELECT m,r.region,p.name category,p.name product, sum(CASE WHEN s.ended=m THEN 0 ELSE p.fee END) mrr,
count(*) FILTER(WHERE s.ended IS DISTINCT FROM m) subscribers,count(*) FILTER(WHERE s.ended=m) churn
FROM raw.subscriptions s JOIN raw.plans p ON s.plan_id=p.id JOIN raw.regions r ON r.id=s.region_id
CROSS JOIN generate_series(0,35)m WHERE started<=m AND (ended IS NULL OR ended>=m) GROUP BY 1,2,3,4;
CREATE TABLE raw.stock AS SELECT m,i product_id,j depot, CASE WHEN m=34 AND j=2 THEN 0 ELSE (i*721+j*113+m*31)%1100 END available,
(i*17+j*41+m*71)%250 received,(i*97+j*17+m*29)%240 shipped FROM generate_series(0,35)m,generate_series(1,15)i,generate_series(1,4)j;
ALTER TABLE raw.stock ADD FOREIGN KEY(product_id) REFERENCES raw.products;
ALTER TABLE raw.stock ADD FOREIGN KEY(depot) REFERENCES raw.regions;
CREATE MATERIALIZED VIEW analytics.inventory AS SELECT m,region,category,product,available stock,received,shipped
FROM raw.stock s JOIN raw.products p ON s.product_id=p.id JOIN raw.regions r ON r.id=s.depot JOIN raw.categories c ON c.id=p.category_id;
-- Expose relation names and keys without granting access to private source columns.
CREATE VIEW analytics.links AS
SELECT CASE WHEN t.relname='subscriptions' THEN 'saas' WHEN t.relname='stock' THEN 'inventory' ELSE 'sales' END dataset,
t.relname source_table,a.attname source_key,u.relname target_table,b.attname target_key
FROM pg_constraint c JOIN pg_class t ON c.conrelid=t.oid JOIN pg_class u ON c.confrelid=u.oid
JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=c.conkey[1]
JOIN pg_attribute b ON b.attrelid=u.oid AND b.attnum=c.confkey[1]
WHERE c.contype='f' AND t.relnamespace='raw'::regnamespace;
GRANT SELECT ON analytics.links TO qc_reader;
GRANT USAGE ON SCHEMA analytics TO qc_reader;
GRANT SELECT ON analytics.sales,analytics.saas,analytics.inventory TO qc_reader;
COMMIT;
-- Optional local lexical vector index in the Compose image
SELECT EXISTS(SELECT FROM pg_available_extensions WHERE name='vector') AS hasvec \gset
\if :hasvec
CREATE EXTENSION vector SCHEMA analytics;
\endif
