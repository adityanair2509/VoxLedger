-- Self-checking tests. Run as a superuser on a scratch database after 001 and 002.
-- Everything is rolled back.
\set ON_ERROR_STOP on
BEGIN;
CREATE FUNCTION expect_fail(q text, label text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
  BEGIN EXECUTE q; SET CONSTRAINTS ALL IMMEDIATE;
  EXCEPTION WHEN others THEN SET CONSTRAINTS ALL DEFERRED; RETURN 'PASS ' || label || ' -> ' || SQLERRM; END;
  RAISE EXCEPTION 'FAIL: % was accepted', label;
END $$;

-- Like expect_fail, but the error must also contain the expected text.
CREATE FUNCTION expect_error(q text, want text, label text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE r text;
BEGIN
  r := expect_fail(q, label);
  IF position(want in r) = 0 THEN RAISE EXCEPTION 'FAIL: % wrong error: %', label, r; END IF;
  RETURN r;
END $$;

INSERT INTO businesses(id,name) VALUES ('00000000-0000-0000-0000-00000000000a','A'),
                                       ('00000000-0000-0000-0000-00000000000b','B');
INSERT INTO customers(id,business_id,name) VALUES
 ('00000000-0000-0000-0000-0000000000ca','00000000-0000-0000-0000-00000000000a','Cust A'),
 ('00000000-0000-0000-0000-0000000000cb','00000000-0000-0000-0000-00000000000b','Cust B');
INSERT INTO invoices(id,business_id,customer_id,invoice_number,customer_name,subtotal,tax_total,total,item_count) VALUES
 ('00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-00000000000a',
  '00000000-0000-0000-0000-0000000000ca','T-1','Cust A',1000,50,1050,1);
INSERT INTO invoice_items(business_id,invoice_id,line_no,description,quantity,unit,unit_price,tax_rate,line_subtotal,tax_amount,line_total)
VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000001',1,'Cotton',10,'metre',100,5,1000,50,1050);
SET CONSTRAINTS ALL IMMEDIATE; SET CONSTRAINTS ALL DEFERRED;

SELECT expect_fail($q$INSERT INTO invoices(business_id,customer_id,invoice_number,customer_name,subtotal,tax_total,total,item_count)
 VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000cb','T-2','x',0,0,0,1)$q$,'cross-tenant customer');
SELECT expect_fail($q$INSERT INTO invoices(business_id,customer_id,invoice_number,customer_name,subtotal,tax_total,total,item_count)
 VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000ca','T-3','x',5,0,5,1)$q$,'invoice without items');
SELECT expect_fail($q$UPDATE invoices SET total=1, subtotal=1, tax_total=0$q$,'editing issued totals');
SELECT expect_fail($q$UPDATE invoice_items SET quantity=1$q$,'editing an item');
SELECT expect_fail($q$INSERT INTO invoice_items(business_id,invoice_id,line_no,description,quantity,unit,unit_price,tax_rate,line_subtotal,tax_amount,line_total)
 VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000001',2,'x',1,'m',10,0,10,0,10)$q$,'adding a line later');
SELECT expect_fail($q$INSERT INTO invoice_items(business_id,invoice_id,line_no,description,quantity,unit,unit_price,tax_rate,line_subtotal,tax_amount,line_total)
 VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000001',3,'free',1,'m',0,0,0,0,0)$q$,'adding a zero-value line later');

INSERT INTO payments(business_id,invoice_id,amount,method,idempotency_key,paid_at)
VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000001',400,'upi','k1',now());
SELECT 'PASS partial payment' FROM invoice_balances WHERE payment_status='partially_paid' AND balance_due=650;
SELECT expect_fail($q$INSERT INTO payments(business_id,invoice_id,amount,method,idempotency_key,paid_at)
 VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000001',651,'cash','k2',now())$q$,'overpayment');
SELECT expect_fail($q$UPDATE invoices SET status='cancelled', cancelled_at=now()$q$,'cancel with payments');
SELECT expect_fail($q$DELETE FROM payments$q$,'deleting a payment');
SELECT expect_fail($q$DELETE FROM businesses$q$,'deleting a business with history');
INSERT INTO payments(business_id,invoice_id,amount,method,idempotency_key,paid_at)
VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000001',650,'cash','k3',now());
SELECT 'PASS full payment' FROM invoice_balances WHERE payment_status='paid' AND balance_due=0;

-- ===== fixes 1-3: draft conversion =====
INSERT INTO customers(id,business_id,name) VALUES
 ('00000000-0000-0000-0000-0000000000c2','00000000-0000-0000-0000-00000000000a','Cust A2');
INSERT INTO invoice_drafts(id,business_id,customer_id,status) VALUES
 ('00000000-0000-0000-0000-0000000000d1','00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000ca','open'),
 ('00000000-0000-0000-0000-0000000000d2','00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000ca','discarded');
INSERT INTO invoice_draft_items(business_id,draft_id,line_no,description,quantity,unit,unit_price,tax_rate)
VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000d1',1,'Silk',2,'metre',100,5);
SELECT CASE WHEN version=2 THEN 'PASS adding a draft line bumps the version' ELSE 'FAIL: version ' || version END
  FROM invoice_drafts WHERE id='00000000-0000-0000-0000-0000000000d1';

-- args: draft, customer, version, quantity, subtotal, tax, total
CREATE FUNCTION convert_sql(d text, c text, v int, qty int, sub int, tax int, tot int) RETURNS text LANGUAGE sql AS $f$
 SELECT format($q$
  INSERT INTO invoices(id,business_id,customer_id,draft_id,draft_version,invoice_number,customer_name,subtotal,tax_total,total,item_count)
  VALUES ('00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-00000000000a',
   '00000000-0000-0000-0000-0000000000%s','00000000-0000-0000-0000-0000000000%s',%s,'D-1','Cust',%s,%s,%s,1);
  INSERT INTO invoice_items(business_id,invoice_id,line_no,description,quantity,unit,unit_price,tax_rate,line_subtotal,tax_amount,line_total)
  VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000002',1,'Silk',%s,'metre',100,5,%s,%s,%s)
 $q$, c, d, v, sub, tax, tot, qty, sub, tax, tot) $f$;

SELECT expect_error(convert_sql('d2','ca',1,2,200,10,210), 'not open', 'converting a discarded draft');
SELECT expect_error(convert_sql('d1','c2',2,2,200,10,210), 'customer does not match', 'converting for another customer');
SELECT expect_error(convert_sql('d1','ca',1,2,200,10,210), 'draft changed', 'converting a stale version');
SELECT expect_error(convert_sql('d1','ca',2,4,400,20,420), 'do not match the approved draft', 'lines that differ from the draft');
SELECT expect_error($q$UPDATE invoice_drafts SET status='confirmed' WHERE id='00000000-0000-0000-0000-0000000000d1'$q$,
 'must have an invoice', 'confirming a draft without an invoice');
SELECT CASE WHEN status='open' THEN 'PASS failed conversions leave the draft open' ELSE 'FAIL: ' || status END
  FROM invoice_drafts WHERE id='00000000-0000-0000-0000-0000000000d1';

DO $$ BEGIN EXECUTE convert_sql('d1','ca',2,2,200,10,210); END $$;
SET CONSTRAINTS ALL IMMEDIATE; SET CONSTRAINTS ALL DEFERRED;
SELECT CASE WHEN status='confirmed' THEN 'PASS valid conversion confirms the draft' ELSE 'FAIL: ' || status END
  FROM invoice_drafts WHERE id='00000000-0000-0000-0000-0000000000d1';

SELECT expect_error($q$UPDATE invoice_drafts SET status='open' WHERE id='00000000-0000-0000-0000-0000000000d1'$q$,
 'confirmed draft cannot be changed', 'reopening a confirmed draft');
SELECT expect_error($q$DELETE FROM invoice_drafts WHERE id='00000000-0000-0000-0000-0000000000d1'$q$,
 'confirmed draft cannot be changed', 'deleting a confirmed draft');
SELECT expect_error($q$UPDATE invoice_draft_items SET quantity=9 WHERE draft_id='00000000-0000-0000-0000-0000000000d1'$q$,
 'items of a confirmed draft', 'editing a confirmed draft line');
SELECT expect_error($q$DELETE FROM invoice_draft_items WHERE draft_id='00000000-0000-0000-0000-0000000000d1'$q$,
 'items of a confirmed draft', 'deleting a confirmed draft line');
SELECT expect_error($q$INSERT INTO invoice_draft_items(business_id,draft_id,line_no) VALUES
 ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000d1',2)$q$,
 'items of a confirmed draft', 'adding a confirmed draft line');

INSERT INTO invoice_draft_items(business_id,draft_id,line_no) VALUES
 ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000d2',1);
DELETE FROM invoice_drafts WHERE id='00000000-0000-0000-0000-0000000000d2';
SELECT CASE WHEN count(*)=0 THEN 'PASS unconfirmed draft still deletes with its lines' ELSE 'FAIL cascade' END
  FROM invoice_draft_items WHERE draft_id='00000000-0000-0000-0000-0000000000d2';

-- ===== fixes 10 and 11: cancellation and deliveries =====
INSERT INTO invoice_deliveries(business_id,invoice_id,recipient,status,provider_message_id) VALUES
 ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000002','p','pending',NULL),
 ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000002','s','sent','m1');
UPDATE invoices SET status='cancelled', cancelled_at=now(), cancellation_reason='wrong rate'
 WHERE id='00000000-0000-0000-0000-000000000002';
SELECT CASE WHEN string_agg(recipient||':'||status, ',' ORDER BY recipient)='p:failed,s:sent'
  THEN 'PASS cancelling stops pending deliveries only' ELSE 'FAIL deliveries' END
  FROM invoice_deliveries WHERE invoice_id='00000000-0000-0000-0000-000000000002';

SELECT expect_error($q$UPDATE invoices SET cancelled_at=now()-interval '1 day' WHERE id='00000000-0000-0000-0000-000000000002'$q$,
 'write-once', 'changing the cancellation time');
SELECT expect_error($q$UPDATE invoices SET cancellation_reason='other' WHERE id='00000000-0000-0000-0000-000000000002'$q$,
 'write-once', 'changing the cancellation reason');
SELECT expect_error($q$UPDATE invoices SET cancellation_reason=NULL WHERE id='00000000-0000-0000-0000-000000000002'$q$,
 'write-once', 'clearing the cancellation reason');
SELECT expect_error($q$INSERT INTO invoice_deliveries(business_id,invoice_id,recipient) VALUES
 ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000002','x')$q$,
 'cancelled invoice', 'new delivery of a cancelled invoice');
SELECT expect_error($q$UPDATE invoice_deliveries SET status='pending' WHERE recipient='p'$q$,
 'cancelled invoice', 'requeueing a delivery of a cancelled invoice');
UPDATE invoice_deliveries SET status='delivered' WHERE recipient='s';
SELECT 'PASS delivery report for an already sent message is recorded'
  FROM invoice_deliveries WHERE recipient='s' AND status='delivered';

-- ===== draft header changes invalidate an approval =====
INSERT INTO conversations(id,business_id,participant_phone) VALUES
 ('00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-00000000000a','p1');
INSERT INTO invoice_drafts(id,business_id,customer_id) VALUES
 ('00000000-0000-0000-0000-0000000000d3','00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000ca');
INSERT INTO invoice_draft_items(business_id,draft_id,line_no,description,quantity,unit,unit_price,tax_rate)
VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-0000000000d3',1,'Silk',2,'metre',100,5);

CREATE FUNCTION expect_version(want int, label text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE got int;
BEGIN
  SELECT version INTO got FROM invoice_drafts WHERE id='00000000-0000-0000-0000-0000000000d3';
  IF got IS DISTINCT FROM want THEN RAISE EXCEPTION 'FAIL: % (version %, wanted %)', label, got, want; END IF;
  RETURN 'PASS ' || label;
END $$;
CREATE FUNCTION convert_d3(cust text, v int) RETURNS text LANGUAGE sql AS $f$
 SELECT format($q$
  INSERT INTO invoices(id,business_id,customer_id,draft_id,draft_version,invoice_number,customer_name,subtotal,tax_total,total,item_count)
  VALUES ('00000000-0000-0000-0000-000000000003','00000000-0000-0000-0000-00000000000a',
   '00000000-0000-0000-0000-0000000000%s','00000000-0000-0000-0000-0000000000d3',%s,'D-3','Cust',200,10,210,1);
  INSERT INTO invoice_items(business_id,invoice_id,line_no,description,quantity,unit,unit_price,tax_rate,line_subtotal,tax_amount,line_total)
  VALUES ('00000000-0000-0000-0000-00000000000a','00000000-0000-0000-0000-000000000003',1,'Silk',2,'metre',100,5,200,10,210)
 $q$, cust, v) $f$;

UPDATE invoice_drafts SET customer_id='00000000-0000-0000-0000-0000000000c2' WHERE id='00000000-0000-0000-0000-0000000000d3';
SELECT expect_version(3, 'changing the customer bumps the version');
SELECT expect_error(convert_d3('c2',2), 'draft changed', 'approval from before a customer change');
UPDATE invoice_drafts SET customer_id='00000000-0000-0000-0000-0000000000ca' WHERE id='00000000-0000-0000-0000-0000000000d3';
SELECT expect_version(4, 'changing the customer back bumps again');
UPDATE invoice_drafts SET conversation_id='00000000-0000-0000-0000-0000000000e1' WHERE id='00000000-0000-0000-0000-0000000000d3';
SELECT expect_version(5, 'changing the conversation bumps the version');
UPDATE invoice_drafts SET status='discarded' WHERE id='00000000-0000-0000-0000-0000000000d3';
UPDATE invoice_drafts SET status='open' WHERE id='00000000-0000-0000-0000-0000000000d3';
SELECT expect_version(7, 'discarding and reopening bump the version');
UPDATE invoice_drafts SET customer_id=customer_id WHERE id='00000000-0000-0000-0000-0000000000d3';
SELECT expect_version(7, 'an update that changes nothing keeps the version');
UPDATE invoice_drafts SET external_ref='x', version=version+1 WHERE id='00000000-0000-0000-0000-0000000000d3';
SELECT expect_version(8, 'a caller increment is not counted twice');
SELECT expect_error($q$UPDATE invoice_drafts SET version=2 WHERE id='00000000-0000-0000-0000-0000000000d3'$q$,
 'cannot go backwards', 'lowering the version');
DO $$ BEGIN EXECUTE convert_d3('ca',8); END $$;
SET CONSTRAINTS ALL IMMEDIATE; SET CONSTRAINTS ALL DEFERRED;
SELECT expect_version(8, 'the current version converts and confirming does not bump it');

CREATE ROLE vl_test NOLOGIN;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO vl_test;
SET LOCAL ROLE vl_test;
SELECT set_config('app.business_id','00000000-0000-0000-0000-00000000000b',true);
SELECT CASE WHEN count(*)=0 THEN 'PASS tenant B sees no A invoices' ELSE 'FAIL RLS' END FROM invoice_balances;
SELECT CASE WHEN count(*)=1 THEN 'PASS tenant B sees only its customer' ELSE 'FAIL RLS' END FROM customers;
ROLLBACK;
