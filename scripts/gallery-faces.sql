-- One person's labelled faces from gallery.winlab.tw, read only. Run on the
-- gallery machine with -v member=<users.id>:
--   sudo docker compose exec -T postgres sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB -At -q -v member=...' < gallery-faces.sql
set default_transaction_read_only = on;
select json_agg(json_build_object(
  'face', f.id, 'photo', p.id, 'name', p.name, 'taken_at', p.taken_at,
  'score', f.score, 'labeled_by', f.labeled_by, 'vector', f.vector))
from faces f join photos p on p.id = f.photo_id
where f.member_id = :'member';
