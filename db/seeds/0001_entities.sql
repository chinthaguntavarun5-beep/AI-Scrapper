-- db/seeds/0001_entities.sql
-- Canonical AI-ecosystem entity seed list (D-13; FR-50, FR-51, FR-52, FR-55).
--
-- THIS IS VERSIONED REFERENCE DATA, NOT CODE. It lives with the schema so a
-- human can review, correct, and extend it in a diff. Adding an entity means
-- adding one row to seed_entity; adding a spelling the pipeline keeps missing
-- means adding one row to seed_alias. Nothing else changes.
--
-- IDEMPOTENT: re-running this file never duplicates an entity or an alias.
-- Entities upsert on normalized_name; aliases are inserted-if-absent.
-- Apply with:  python db/migrate.py --db <path> --seed
--
-- NORMALIZATION: computed here as lower(trim(x)). Every value below is ASCII,
-- single-spaced and already trimmed, so this is identical to the full
-- normalization contract in migration 0003 (NFKC + casefold + whitespace
-- collapse + edge punctuation strip). Keep new entries in that same form.
--
-- CONSTRAINT REMINDER (enforced by the schema, not by convention):
--   * an alias may not be claimed by two entities;
--   * an alias may not equal any canonical name, and vice versa.
-- A seed edit that breaks either of those fails loudly instead of producing a
-- wrong merge (FR-6). Generic English words are deliberately avoided as aliases
-- for the same reason.

CREATE TEMP TABLE seed_entity (
    canonical TEXT NOT NULL,
    homepage  TEXT,
    category  TEXT
);

INSERT INTO seed_entity (canonical, homepage, category) VALUES
    -- Foundation-model labs
    ('OpenAI',                  'https://openai.com',              'foundation-model'),
    ('Anthropic',               'https://www.anthropic.com',       'foundation-model'),
    ('Google DeepMind',         'https://deepmind.google',         'foundation-model'),
    ('Mistral AI',              'https://mistral.ai',              'foundation-model'),
    ('Cohere',                  'https://cohere.com',              'foundation-model'),
    ('xAI',                     'https://x.ai',                    'foundation-model'),
    ('Stability AI',            'https://stability.ai',            'foundation-model'),
    ('AI21 Labs',               'https://www.ai21.com',            'foundation-model'),
    ('Aleph Alpha',             'https://aleph-alpha.com',         'foundation-model'),
    ('Reka AI',                 'https://www.reka.ai',             'foundation-model'),
    ('Liquid AI',               'https://www.liquid.ai',           'foundation-model'),
    ('Sakana AI',               'https://sakana.ai',               'foundation-model'),
    ('DeepSeek',                'https://www.deepseek.com',        'foundation-model'),
    ('Moonshot AI',             'https://www.moonshot.cn',         'foundation-model'),
    ('Zhipu AI',                'https://www.zhipuai.cn',          'foundation-model'),
    ('MiniMax',                 'https://www.minimaxi.com',        'foundation-model'),
    ('01.AI',                   'https://www.01.ai',               'foundation-model'),
    ('Black Forest Labs',       'https://blackforestlabs.ai',      'foundation-model'),
    ('Inflection AI',           'https://inflection.ai',           'foundation-model'),
    ('Adept AI',                'https://www.adept.ai',            'foundation-model'),
    ('Contextual AI',           'https://contextual.ai',           'foundation-model'),
    ('Poolside',                'https://poolside.ai',             'foundation-model'),

    -- Platforms, tooling and infrastructure
    ('Hugging Face',            'https://huggingface.co',          'platform'),
    ('Databricks',              'https://www.databricks.com',      'platform'),
    ('Scale AI',                'https://scale.com',               'data'),
    ('Weights & Biases',        'https://wandb.ai',                'mlops'),
    ('LangChain',               'https://www.langchain.com',       'framework'),
    ('LlamaIndex',              'https://www.llamaindex.ai',       'framework'),
    ('Replicate',               'https://replicate.com',           'inference'),
    ('Together AI',             'https://www.together.ai',         'inference'),
    ('Fireworks AI',            'https://fireworks.ai',            'inference'),
    ('Groq',                    'https://groq.com',                'inference-hardware'),
    ('Cerebras Systems',        'https://www.cerebras.net',        'inference-hardware'),
    ('SambaNova Systems',       'https://sambanova.ai',            'inference-hardware'),
    ('Modal Labs',              'https://modal.com',               'infrastructure'),
    ('Anyscale',                'https://www.anyscale.com',        'infrastructure'),
    ('Baseten',                 'https://www.baseten.co',          'infrastructure'),
    ('OpenRouter',              'https://openrouter.ai',           'inference'),

    -- Vector / retrieval
    ('Pinecone',                'https://www.pinecone.io',         'vector-db'),
    ('Weaviate',                'https://weaviate.io',             'vector-db'),
    ('Qdrant',                  'https://qdrant.tech',             'vector-db'),
    ('Chroma',                  'https://www.trychroma.com',       'vector-db'),

    -- Applications
    ('Perplexity AI',           'https://www.perplexity.ai',       'application'),
    ('Character.AI',            'https://character.ai',            'application'),
    ('Midjourney',              'https://www.midjourney.com',      'application'),
    ('Runway',                  'https://runwayml.com',            'application'),
    ('ElevenLabs',              'https://elevenlabs.io',           'application'),
    ('Synthesia',               'https://www.synthesia.io',        'application'),
    ('Luma AI',                 'https://lumalabs.ai',             'application'),
    ('Suno',                    'https://suno.com',                'application'),
    ('Udio',                    'https://www.udio.com',            'application'),
    ('Pika Labs',               'https://pika.art',                'application'),
    ('Descript',                'https://www.descript.com',        'application'),
    ('Jasper',                  'https://www.jasper.ai',           'application'),
    ('Copy.ai',                 'https://www.copy.ai',             'application'),
    ('Harvey',                  'https://www.harvey.ai',           'application'),
    ('Glean',                   'https://www.glean.com',           'application'),
    ('Sierra AI',               'https://sierra.ai',               'application'),
    ('Hebbia',                  'https://www.hebbia.ai',           'application'),
    ('Abridge',                 'https://www.abridge.com',         'application'),
    ('Cresta',                  'https://cresta.com',              'application'),

    -- Developer / coding agents
    ('Anysphere',               'https://cursor.com',              'developer-tools'),
    ('Windsurf',                'https://windsurf.com',            'developer-tools'),
    ('Cognition AI',            'https://cognition.ai',            'developer-tools'),
    ('Replit',                  'https://replit.com',              'developer-tools'),
    ('Magic AI',                'https://magic.dev',               'developer-tools'),

    -- Speech, embeddings, evaluation
    ('Deepgram',                'https://deepgram.com',            'speech'),
    ('AssemblyAI',              'https://www.assemblyai.com',      'speech'),
    ('Hume AI',                 'https://www.hume.ai',             'speech'),
    ('Voyage AI',               'https://www.voyageai.com',        'embeddings'),
    ('Arize AI',                'https://arize.com',               'observability'),
    ('Langfuse',                'https://langfuse.com',            'observability'),

    -- Robotics / embodied
    ('Figure AI',               'https://www.figure.ai',           'robotics'),
    ('Physical Intelligence',   'https://www.physicalintelligence.company', 'robotics'),
    ('Skild AI',                'https://www.skild.ai',            'robotics'),
    ('World Labs',              'https://www.worldlabs.ai',        'spatial-ai');

CREATE TEMP TABLE seed_alias (
    canonical TEXT NOT NULL,
    alias     TEXT NOT NULL,
    kind      TEXT NOT NULL
);

INSERT INTO seed_alias (canonical, alias, kind) VALUES
    ('OpenAI',                'OpenAI, Inc.',                'legal'),
    ('OpenAI',                'Open AI',                     'misspelling'),
    ('OpenAI',                'openai.com',                  'domain'),
    ('Anthropic',             'Anthropic PBC',               'legal'),
    ('Anthropic',             'anthropic.com',               'domain'),
    ('Google DeepMind',       'DeepMind',                    'name'),
    ('Google DeepMind',       'DeepMind Technologies',       'legal'),
    ('Google DeepMind',       'deepmind.com',                'domain'),
    ('Google DeepMind',       'deepmind.google',             'domain'),
    ('Mistral AI',            'Mistral',                     'name'),
    ('Mistral AI',            'mistral.ai',                  'domain'),
    ('Cohere',                'Cohere Inc.',                 'legal'),
    ('Cohere',                'Cohere AI',                   'name'),
    ('Cohere',                'cohere.com',                  'domain'),
    ('xAI',                   'X.AI Corp',                   'legal'),
    ('xAI',                   'x.ai',                        'domain'),
    ('Stability AI',          'StabilityAI',                 'misspelling'),
    ('Stability AI',          'stability.ai',                'domain'),
    ('AI21 Labs',             'AI21',                        'abbrev'),
    ('AI21 Labs',             'ai21.com',                    'domain'),
    ('Aleph Alpha',           'aleph-alpha.com',             'domain'),
    ('Reka AI',               'Reka',                        'name'),
    ('Reka AI',               'reka.ai',                     'domain'),
    ('Liquid AI',             'liquid.ai',                   'domain'),
    ('Sakana AI',             'Sakana',                      'name'),
    ('Sakana AI',             'sakana.ai',                   'domain'),
    ('DeepSeek',              'DeepSeek AI',                 'name'),
    ('DeepSeek',              'deepseek.com',                'domain'),
    ('Moonshot AI',           'Kimi',                        'name'),
    ('Moonshot AI',           'Moonshot',                    'name'),
    ('Zhipu AI',              'Zhipu',                       'name'),
    ('Zhipu AI',              'Z.ai',                        'name'),
    ('MiniMax',               'MiniMax AI',                  'name'),
    ('01.AI',                 'Zero One AI',                 'name'),
    ('Black Forest Labs',     'BFL',                         'abbrev'),
    ('Black Forest Labs',     'blackforestlabs.ai',          'domain'),
    ('Inflection AI',         'Inflection',                  'name'),
    ('Inflection AI',         'inflection.ai',               'domain'),
    ('Adept AI',              'Adept',                       'name'),
    ('Adept AI',              'Adept AI Labs',               'legal'),
    ('Contextual AI',         'contextual.ai',               'domain'),
    ('Poolside',              'poolside.ai',                 'domain'),

    ('Hugging Face',          'HuggingFace',                 'misspelling'),
    ('Hugging Face',          'Hugging Face, Inc.',          'legal'),
    ('Hugging Face',          'huggingface.co',              'domain'),
    ('Hugging Face',          'HF',                          'abbrev'),
    ('Databricks',            'Databricks, Inc.',            'legal'),
    ('Databricks',            'databricks.com',              'domain'),
    ('Scale AI',              'Scale',                       'name'),
    ('Scale AI',              'scale.com',                   'domain'),
    ('Weights & Biases',      'Weights and Biases',          'name'),
    ('Weights & Biases',      'WandB',                       'abbrev'),
    ('Weights & Biases',      'W&B',                         'abbrev'),
    ('Weights & Biases',      'wandb.ai',                    'domain'),
    ('LangChain',             'LangChain, Inc.',             'legal'),
    ('LangChain',             'langchain.com',               'domain'),
    ('LlamaIndex',            'Llama Index',                 'misspelling'),
    ('LlamaIndex',            'llamaindex.ai',               'domain'),
    ('Replicate',             'replicate.com',               'domain'),
    ('Together AI',           'Together',                    'name'),
    ('Together AI',           'Together Computer',           'legal'),
    ('Together AI',           'together.ai',                 'domain'),
    ('Fireworks AI',          'Fireworks',                   'name'),
    ('Fireworks AI',          'fireworks.ai',                'domain'),
    ('Groq',                  'Groq, Inc.',                  'legal'),
    ('Groq',                  'groq.com',                    'domain'),
    ('Cerebras Systems',      'Cerebras',                    'name'),
    ('Cerebras Systems',      'cerebras.net',                'domain'),
    ('SambaNova Systems',     'SambaNova',                   'name'),
    ('SambaNova Systems',     'sambanova.ai',                'domain'),
    ('Modal Labs',            'Modal',                       'name'),
    ('Modal Labs',            'modal.com',                   'domain'),
    ('Anyscale',              'anyscale.com',                'domain'),
    ('Baseten',               'baseten.co',                  'domain'),
    ('OpenRouter',            'openrouter.ai',               'domain'),

    ('Pinecone',              'Pinecone Systems',            'legal'),
    ('Pinecone',              'pinecone.io',                 'domain'),
    ('Weaviate',              'weaviate.io',                 'domain'),
    ('Qdrant',                'qdrant.tech',                 'domain'),
    ('Chroma',                'ChromaDB',                    'name'),
    ('Chroma',                'trychroma.com',               'domain'),

    ('Perplexity AI',         'Perplexity',                  'name'),
    ('Perplexity AI',         'perplexity.ai',               'domain'),
    ('Character.AI',          'Character AI',                'name'),
    ('Character.AI',          'CharacterAI',                 'misspelling'),
    ('Midjourney',            'Mid Journey',                 'misspelling'),
    ('Midjourney',            'midjourney.com',              'domain'),
    ('Runway',                'Runway ML',                   'name'),
    ('Runway',                'RunwayML',                    'misspelling'),
    ('Runway',                'runwayml.com',                'domain'),
    ('ElevenLabs',            'Eleven Labs',                 'misspelling'),
    ('ElevenLabs',            'elevenlabs.io',               'domain'),
    ('Synthesia',             'synthesia.io',                'domain'),
    ('Luma AI',               'Luma Labs',                   'name'),
    ('Luma AI',               'lumalabs.ai',                 'domain'),
    ('Suno',                  'Suno AI',                     'name'),
    ('Suno',                  'suno.com',                    'domain'),
    ('Udio',                  'udio.com',                    'domain'),
    ('Pika Labs',             'Pika',                        'name'),
    ('Pika Labs',             'pika.art',                    'domain'),
    ('Descript',              'descript.com',                'domain'),
    ('Jasper',                'Jasper AI',                   'name'),
    ('Jasper',                'jasper.ai',                   'domain'),
    ('Copy.ai',               'CopyAI',                      'misspelling'),
    ('Harvey',                'Harvey AI',                   'name'),
    ('Harvey',                'harvey.ai',                   'domain'),
    ('Glean',                 'Glean Technologies',          'legal'),
    ('Glean',                 'glean.com',                   'domain'),
    ('Sierra AI',             'sierra.ai',                   'domain'),
    ('Hebbia',                'hebbia.ai',                   'domain'),
    ('Abridge',               'Abridge AI',                  'name'),
    ('Abridge',               'abridge.com',                 'domain'),
    ('Cresta',                'Cresta AI',                   'name'),
    ('Cresta',                'cresta.com',                  'domain'),

    ('Anysphere',             'Cursor',                      'name'),
    ('Anysphere',             'Anysphere Inc.',              'legal'),
    ('Anysphere',             'cursor.com',                  'domain'),
    ('Windsurf',              'Codeium',                     'name'),
    ('Windsurf',              'codeium.com',                 'domain'),
    ('Windsurf',              'windsurf.com',                'domain'),
    ('Cognition AI',          'Cognition',                   'name'),
    ('Cognition AI',          'Cognition Labs',              'name'),
    ('Cognition AI',          'cognition.ai',                'domain'),
    ('Replit',                'replit.com',                  'domain'),
    ('Magic AI',              'magic.dev',                   'domain'),

    ('Deepgram',              'deepgram.com',                'domain'),
    ('AssemblyAI',            'Assembly AI',                 'misspelling'),
    ('AssemblyAI',            'assemblyai.com',              'domain'),
    ('Hume AI',               'Hume',                        'name'),
    ('Hume AI',               'hume.ai',                     'domain'),
    ('Voyage AI',             'VoyageAI',                    'misspelling'),
    ('Voyage AI',             'voyageai.com',                'domain'),
    ('Arize AI',              'Arize',                       'name'),
    ('Arize AI',              'arize.com',                   'domain'),
    ('Langfuse',              'langfuse.com',                'domain'),

    ('Figure AI',             'Figure',                      'name'),
    ('Figure AI',             'figure.ai',                   'domain'),
    ('Physical Intelligence', 'Physical Intelligence Inc.',  'legal'),
    ('Physical Intelligence', 'physicalintelligence.company','domain'),
    ('Skild AI',              'Skild',                       'name'),
    ('Skild AI',              'skild.ai',                    'domain'),
    ('World Labs',            'worldlabs.ai',                'domain');

-- Upsert entities. ON CONFLICT on the normalized name means an edit to
-- capitalization, homepage or category is picked up on re-seed; a re-run with no
-- edits is a no-op that only touches updated_at.
INSERT INTO canonical_entity (canonical_name, normalized_name, homepage, category)
SELECT canonical, lower(trim(canonical)), homepage, category
  FROM seed_entity
 WHERE true      -- required: disambiguates ON CONFLICT from a join constraint
    ON CONFLICT (normalized_name) DO UPDATE SET
        canonical_name = excluded.canonical_name,
        homepage       = excluded.homepage,
        category       = excluded.category,
        updated_at     = strftime('%Y-%m-%dT%H:%M:%fZ','now');

-- Insert aliases that are not already present. A removed alias is NOT deleted
-- here: aliases are additive reference data and removing one is a deliberate
-- human action, not a side effect of re-seeding.
INSERT INTO entity_alias (entity_id, alias, normalized_alias, alias_kind)
SELECT e.id, s.alias, lower(trim(s.alias)), s.kind
  FROM seed_alias s
  JOIN canonical_entity e ON e.normalized_name = lower(trim(s.canonical))
 WHERE true      -- required: disambiguates ON CONFLICT from the JOIN's ON
    ON CONFLICT (normalized_alias) DO NOTHING;

DROP TABLE seed_entity;
DROP TABLE seed_alias;
