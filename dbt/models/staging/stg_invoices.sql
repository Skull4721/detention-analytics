-- One row per (load, stop) even if detention was invoiced in pieces.
select
    load_id,
    stop_type,
    sum(detention_billed) as detention_billed,
    min(invoice_date) as first_invoice_date
from {{ source('raw', 'invoices') }}
group by load_id, stop_type
