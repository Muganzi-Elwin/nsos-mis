# Model and relationship summary for the ERD

Eight conceptual entities: Django User plus seven `mis` models. Django's standard
Group, Permission, session and content-type tables support authentication and are
not additional NSOS business entities. All business primary keys are generated
BigAutoFields; User uses Django's standard primary key.

| Entity | Key fields | Relationships / rules |
| --- | --- | --- |
| User (Django) | username unique; hashed password; names; is_active; built-in access flags | 1:N Purchase as creator; 1:N Sale as user; M:N Group through built-in auth tables |
| Category | name unique | 1:N Product; referenced category cannot be deleted |
| Product | code unique; indexed name; selling_price Decimal(14,2); opening_stock; current_stock; reorder_level; is_active | N:1 Category; 1:N PurchaseItem; 1:N SaleItem; stock/price nonnegative; opening stock fixed after creation |
| Supplier | name unique; optional phone; optional address | 1:N Purchase; historical supplier protected |
| Purchase | indexed date; status recorded/received; nullable received_at | N:1 Supplier; N:1 User creator; 1:N PurchaseItem; receipt time must agree with status |
| PurchaseItem | positive quantity; unit_cost Decimal(14,2) | N:1 Purchase; N:1 Product; unique (purchase, product); nonnegative cost; computed line_total property |
| Sale | indexed date; total_amount Decimal(14,2) | N:1 User; 1:N SaleItem; nonnegative total; immutable completed record |
| SaleItem | positive quantity; unit_price Decimal(14,2); line_total Decimal(14,2) | N:1 Sale; N:1 Product; unique (sale, product); nonnegative price; line total = quantity × price at currency precision |

Every business foreign key uses `on_delete=PROTECT`. Application views expose no
transaction or reference-data deletion. Product deactivation preserves all history;
user deactivation preserves creator/cashier references. Units are whole integers.
Monetary values are UGX Decimal amounts with two fractional places; prices and
costs on item rows are transaction snapshots.

Purchase totals are computed from quantity × unit_cost without a redundant header
column. Sale totals are computed and persisted atomically with their item rows.
Application validation requires 1–100 distinct products per transaction. SQLite
constraints enforce nonnegative values, positive quantities, uniqueness and receipt
state; cross-row sale-header sum consistency is enforced by the stock service.

```mermaid
erDiagram
    USER ||--o{ PURCHASE : records
    USER ||--o{ SALE : completes
    CATEGORY ||--o{ PRODUCT : classifies
    SUPPLIER ||--o{ PURCHASE : supplies
    PURCHASE ||--|{ PURCHASE_ITEM : contains
    PRODUCT ||--o{ PURCHASE_ITEM : purchased_as
    SALE ||--|{ SALE_ITEM : contains
    PRODUCT ||--o{ SALE_ITEM : sold_as
```

The minimum one-item cardinality describes application workflows. A developer can
create an empty header through raw ORM/SQL, which is outside normal UI; an empty
purchase cannot be received. The service refuses empty sales/purchase requests.

## Stock flow for later process diagrams

- Product creation: `current_stock = opening_stock`.
- Record purchase: validate active products, supplier, positive units and costs;
  insert recorded header/items; **no stock change**.
- Receive purchase: begin IMMEDIATE atomic transaction; require recorded status;
  conditionally set received status/time; add each item quantity; commit together.
- Complete sale: begin IMMEDIATE atomic transaction; reload active products and
  stored prices; conditionally subtract each quantity if stock suffices; create
  sale and price snapshots; commit together. Any failure rolls everything back.
- Invariant: `current_stock = opening_stock + received purchase units - sold units`.
- Recorded purchases may later receive even if a product has since been deactivated:
  this completes the existing procurement obligation; the product stays inactive.
