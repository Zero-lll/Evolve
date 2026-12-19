"""Release identifiers and data packaging must move together."""
import json
from pathlib import Path

from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def test_backend_and_miniapp_versions_match():
    package = json.loads((ROOT / 'miniapp/package.json').read_text(encoding='utf-8'))
    assert app.version == package['version'] == '3.1.0'


def test_backend_packaging_requires_catalogues_migrations_and_agent_runtime():
    script = (ROOT / 'scripts/package_cloudbase_backend.ps1').read_text(encoding='utf-8')
    assert '[string]$Version = "3.1.0"' in script
    requirements = script.split('$required = @(', 1)[1].split('\n)', 1)[0]
    for relative in (
        'alembic/versions/0032_agent_queue_position.py',
        'alembic/versions/0033_model_budget.py',
        'alembic/versions/0034_evolve_memory.py',
        'alembic/versions/0035_evolve_events.py',
        'app/evolve/patterns.py',
        'app/evolve/daily.py',
        'app/evolve/agent31.py',
        'app/evolve/closeai.py',
        'app/evolve/candidates.py',
        'app/evolve/rolling.py',
        'app/evolve/fragments.py',
        'app/evolve/provider.py',
        'app/evolve/state.py',
        'app/evolve/trial.py',
        'app/evolve/events.py',
        'app/evolve/api.py',
        'app/evolve/coach.py',
        'app/evolve/memory.py',
        'app/evolve/media/iris.jpg',
        'app/evolve/media/afterglow.mp3',
        'app/models/model_budget.py',
        'app/services/model_budget.py',
        'app/services/agent_symptom_scope.py',
        'app/services/agent_symptom_facts.py',
        'app/schemas/agent_task.py',
        'app/services/agent_evidence_contract.py',
        'app/services/agent_plan_completeness.py',
        'app/services/agent_plan_quantities.py',
        'app/services/agent_run_order.py',
        'app/services/agent_task_state.py',
        'app/services/business_clock.py',
        'app/services/history_status_scope.py',
        'app/services/structured_schema.py',
        'alembic/versions/0031_expand_food_library.py',
        'app/data/food_catalog_v1.json',
        'app/data/FOOD-DATA-NOTICES.md',
        'app/services/food_catalog_v1.py',
        'app/services/food_library.py',
        'alembic/versions/0030_expand_strength_exercises.py',
        'app/data/exercise_catalog_v1.json',
        'app/services/exercise_catalog_v1.py',
        'app/services/exercise_search.py',
    ):
        assert f'"./{relative}"' in requirements
        assert (ROOT / 'backend' / relative).is_file()


def test_runtime_catalogue_preserves_all_reviewed_nutrient_fields():
    runtime = json.loads((ROOT / 'backend/app/data/food_catalog_v1.json').read_text(encoding='utf-8'))
    reviewed = json.loads((ROOT / 'docs/food-source-audit/source-matrix-v3.json').read_text(encoding='utf-8'))
    imported = {entry['key']: entry['fields'] for entry in runtime if entry['new']}
    assert set(imported) == {entry['candidate'] for entry in reviewed['records']}
    for entry in reviewed['records']:
        actual = imported[entry['candidate']]
        assert actual['name_zh'] == entry['proposedName']
        for field, source_key in [('calories_per_100g', 'kcal'), ('protein_g', 'protein_g'),
                                  ('carbs_g', 'carbs_g'), ('fat_g', 'fat_g'), ('fiber_g', 'fiber_g')]:
            assert actual[field] == entry['nutrients'][source_key]
        assert actual['source_reference'] == entry['source']['url']
        assert actual['source_info']['provider'] == entry['provider']


def test_evolve_runtime_media_are_packaged_and_match_the_client():
    import re

    from app.evolve.api import MEDIA, PUBLIC_ASSETS

    client = (ROOT / "miniapp/src/evolve/home/assets.ts").read_text(encoding="utf-8")
    paintings, tracks = client.split("export const tracks", 1)
    filename = r"""\bfile:\s*['"]([^'"]+)['"]"""
    expected = {name + ".jpg" for name in re.findall(filename, paintings)}
    expected.update(name + ".mp3" for name in re.findall(filename, tracks))
    assert MEDIA.resolve().is_relative_to((ROOT / "backend").resolve())
    assert PUBLIC_ASSETS == expected
    assert all((MEDIA / name).is_file() and (MEDIA / name).stat().st_size for name in expected)
