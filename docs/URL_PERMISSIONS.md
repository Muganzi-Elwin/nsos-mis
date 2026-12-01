# URL and role permissions

Roles: **M** Manager, **C** Cashier, **S** Storekeeper. Except login, pages require
an active authenticated account. Views require both the allowed Group and listed
Django permission. An authenticated superuser is the trusted administrative
exception. Anonymous users redirect to login; unauthorized roles receive 403.
Cashier attempts to open another cashier's receipt receive 404.

| URL | Methods / action | Roles | Permission |
| --- | --- | --- | --- |
| `/login/` | GET form, POST login | Public | Django authentication |
| `/logout/` | POST logout | Authenticated session | Django logout |
| `/` | GET role landing redirect | M/C/S | Supported group |
| `/dashboard/` | GET daily/stock summary | M | `mis.view_reports` |
| `/products/` | GET search/filter/page inventory | M/C/S | `mis.view_product` |
| `/products/?low=1` | GET inventory at/below reorder | M/C/S | `mis.view_product` |
| `/products/new/` | GET form, POST create | M | `mis.add_product` |
| `/products/<pk>/edit/` | GET form, POST update/deactivate | M | `mis.change_product` |
| `/categories/` | GET list | M | `mis.view_category` |
| `/categories/new/` | GET form, POST create | M | `mis.add_category` |
| `/categories/<pk>/edit/` | GET form, POST update | M | `mis.change_category` |
| `/suppliers/` | GET list | M | `mis.view_supplier` |
| `/suppliers/new/` | GET form, POST create | M | `mis.add_supplier` |
| `/suppliers/<pk>/edit/` | GET form, POST update | M | `mis.change_supplier` |
| `/purchases/` | GET history | M | `mis.view_purchase` |
| `/purchases/new/` | GET multi-line form, POST record | M | `mis.add_purchase` |
| `/purchases/<pk>/` | GET-only detail / receipt confirmation button | M | `mis.view_purchase` |
| `/purchases/<pk>/receive/` | POST-only full receipt | M | `mis.receive_purchase` |
| `/sales/` | GET history (C: own only) | M/C | `mis.view_sale` |
| `/sales/new/` | GET multi-line form, POST complete | M/C | `mis.add_sale` |
| `/sales/<pk>/receipt/` | GET-only printable receipt (C: own only) | M/C | `mis.view_sale` |
| `/reports/` | GET sales / best seller / purchase reports | M | `mis.view_reports` |
| `/users/` | GET account list without hashes | M | `auth.view_user` |
| `/users/new/` | GET form, POST create account / one role | M | `auth.add_user` |
| `/users/<pk>/edit/` | GET form, POST names / role / active status | M | `auth.change_user` |
| `/users/<pk>/password/` | GET form, POST validated password reset | M | `auth.change_user` |

All state changes are POST-only and CSRF-protected. Read-only lists ignore POST
payloads; transaction detail/receipt endpoints reject POST with 405. No purchase,
sale, product or user delete endpoints exist; no transaction edit endpoints exist;
`/admin/` is not routed. Managers cannot demote/deactivate themselves or remove the
last active Manager; superusers cannot be edited/reset through these forms.

Groups are provisioned idempotently by `post_migrate` and the seed command.
They receive only the listed business permissions; no group can edit/delete sales
or received purchases, and no stock editor exists. Service methods independently
check user role/activity/permission for calls outside views. The built-in User
creation/password forms hash and validate passwords. No credentials are returned
in the account listing.

## Filters and navigation

- Inventory: `q` (code/name/category text), `category` (ID), `status`
  (`active` default / `inactive` / `all`), `low=1`, `page`.
- Reports: optional `start` and `end` in YYYY-MM-DD, inclusive Kampala dates.
  Invalid/reversed dates show errors and no unfiltered totals. Purchases use
  recording date; status and received timestamp appear separately.
- Reports paginate independently using `sales_page` and `purchases_page`, preserving
  dates. Sales and purchase histories use `page`. Lists show 25 rows per page.
- Cashier/storekeeper landing page: inventory; manager landing page: dashboard.
- Print actions use the browser and local print stylesheet, without a network API.
