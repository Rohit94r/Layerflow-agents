# Graph Report - Layerflow-agents  (2026-12-06)

## Corpus Check
- 265 files · ~211,726 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 14 file(s) not represented in the graph (top: (none) 8, .service 2, .example 1)

## Summary
- 3337 nodes · 9891 edges · 149 communities (126 shown, 23 thin omitted)
- Extraction: 95% EXTRACTED · 5% INFERRED · 0% AMBIGUOUS · INFERRED: 447 edges (avg confidence: 0.89)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Activity Page UI
- Clients Page UI
- Content Monitor Agent
- Assistant Backend
- Agent Detail Page
- Extraction Helpers
- Catalogue Page
- Assistant Page UI
- Dataset Detail Page
- DB Models
- SEO Optimizer Agent
- Client Creation CLI
- Content Detail Page
- Runs and Datasets UI
- Agent Routes
- Agent Builder and Rooms UI
- Agent Registry
- Config Validation Runtime
- Connections Delivery
- API Schemas
- CLI Bootstrap
- Catalogue Loader
- Auth Dependencies
- Agent Fetch Helpers
- Content Variants
- Outreach Models
- Core Errors
- SEO Page Analysis Tools
- Web Parsing Utils
- DB Engine
- Community 30
- Community 31
- Community 32
- Community 33
- Community 34
- Community 35
- Community 36
- Community 37
- Community 38
- Community 39
- Community 40
- Community 41
- Community 42
- Community 43
- Community 44
- Community 45
- Community 46
- Community 47
- Community 48
- Community 49
- Community 50
- Community 51
- Community 52
- Community 53
- Community 54
- Community 55
- Community 56
- Community 57
- Community 58
- Community 59
- Community 60
- Community 61
- Community 62
- Community 63
- Community 64
- Community 65
- Community 66
- Community 67
- Community 68
- Community 69
- Community 70
- Community 71
- Community 72
- Community 73
- Community 74
- Community 75
- Community 76
- Community 77
- Community 78
- Community 79
- Community 80
- Community 81
- Community 82
- Community 83
- Community 84
- Community 85
- Community 86
- Community 87
- Community 88
- Community 89
- Community 90
- Community 91
- Community 92
- Community 93
- Community 94
- Community 95
- Community 96
- Community 97
- Community 98
- Community 99
- Community 100
- Community 101
- Community 102
- Community 103
- Community 104
- Community 105
- Community 106
- Community 107
- Community 108
- Community 109
- Community 110
- Community 111
- Community 112
- Community 113
- Community 114
- Community 115
- Community 116
- Community 117
- Community 118
- Community 119
- Community 120
- Community 121
- Community 122
- Community 123
- Community 124
- Community 125
- Community 126
- Community 127
- Community 128
- Community 129
- Community 130
- Community 131
- Community 132
- Community 134
- Community 135
- Community 136
- Community 139
- Community 140
- Community 141
- Community 144
- Community 145
- Community 146
- Community 147
- Community 148

## God Nodes (most connected - your core abstractions)
1. `Principal` - 127 edges
2. `cn()` - 94 edges
3. `get()` - 88 edges
4. `Tenant` - 75 edges
5. `get_settings()` - 66 edges
6. `owned()` - 64 edges
7. `useAction()` - 62 edges
8. `Button` - 55 edges
9. `post()` - 52 edges
10. `invoke()` - 49 edges

## Surprising Connections (you probably didn't know these)
- `SEO Room` --references--> `SEO Room guide`  [INFERRED]
  README.md → docs/rooms/seo-room.md
- `Lead Room` --references--> `Lead Room guide`  [INFERRED]
  README.md → docs/rooms/lead-room.md
- `ask_assistant()` --references--> `tool()`  [EXTRACTED]
  integrations/mcp/layerflow_mcp.py → apps/api/app/platform/tools/__init__.py
- `get_run()` --references--> `tool()`  [EXTRACTED]
  integrations/mcp/layerflow_mcp.py → apps/api/app/platform/tools/__init__.py
- `list_content()` --references--> `tool()`  [EXTRACTED]
  integrations/mcp/layerflow_mcp.py → apps/api/app/platform/tools/__init__.py

## Import Cycles
- 2-file cycle: `apps/api/app/platform/tools/__init__.py -> apps/api/app/platform/tools/impl.py -> apps/api/app/platform/tools/__init__.py`

## Hyperedges (group relationships)
- **VPS deployment guide set** — docs_setup_vps_hostinger_kvm8, docs_setup_vps_kvm4_16gb, scripts_vps_tune_16gb, scripts_vps_install [EXTRACTED 0.90]
- **Client website integration paths** — docs_integrations_nextjs_nextjs, docs_integrations_wordpress_wordpress, docs_integrations_embed_widget_widget, docs_integrations_webhook_webhook, docs_integrations_sdk_sdk [EXTRACTED 1.00]
- **ModelProvider implementations** — docs_decisions_adr_002_ollama_provider_ollamaprovider, docs_decisions_adr_002_ollama_provider_openaicompatprovider, docs_decisions_adr_002_ollama_provider_mockprovider, docs_decisions_adr_002_ollama_provider_modelprovider [EXTRACTED 1.00]
- **PublishAdapter implementations** — docs_decisions_adr_005_publishing_adapters_export_bundle, docs_decisions_adr_005_publishing_adapters_ten_static, docs_decisions_adr_005_publishing_adapters_wordpress_rest, docs_decisions_adr_005_publishing_adapters_webhook [EXTRACTED 1.00]
- **SEO daily articles pipeline** — docs_rooms_seo_room_keyword_picker, docs_rooms_seo_room_topic_researcher, docs_rooms_seo_room_seo_writer, docs_rooms_seo_room_seo_optimizer, docs_rooms_seo_room_image_finder, docs_rooms_seo_room_quality_gate, docs_rooms_seo_room_website_publisher [EXTRACTED 1.00]
- **Lead find and email pipeline** — docs_rooms_lead_room_lead_finder, docs_rooms_lead_room_lead_qualifier, docs_rooms_lead_room_fit_filter, docs_rooms_lead_room_save_leads, docs_rooms_lead_room_outreach_writer [EXTRACTED 1.00]
- **Outreach send safeguards** — docs_rooms_lead_room_human_approval, docs_rooms_lead_room_unsubscribe, docs_rooms_lead_room_suppression_list, docs_rooms_lead_room_daily_cap_pacing [EXTRACTED 1.00]

## Communities (149 total, 23 thin omitted)

### Community 0 - "Activity Page UI"
Cohesion: 0.04
Nodes (66): ActivityPage(), CAT, dayLabel(), F, FILTER_CATS, METRIC_LABEL, minutesLabel(), Row() (+58 more)

### Community 1 - "Clients Page UI"
Cohesion: 0.05
Nodes (63): Clients(), ClientsPage(), ColorPicker(), EditClient(), NewClientWizard(), ROOM_OPTIONS, SWATCHES, W (+55 more)

### Community 2 - "Content Monitor Agent"
Cohesion: 0.05
Nodes (27): _live_urls(), run(), _alt(), AltText, find_for(), run(), run(), EmailOut (+19 more)

### Community 3 - "Assistant Backend"
Cohesion: 0.07
Nodes (39): _acronym(), build_table(), ChatOut, compare_fields(), default_suggestions(), fallback_answer(), _fmt(), keyword_records() (+31 more)

### Community 4 - "Agent Detail Page"
Cohesion: 0.11
Nodes (60): AgentDetailPage(), AgentPage(), Configuration(), fmt(), HistoryTab(), LiveActivity(), OutputsTab(), Overview() (+52 more)

### Community 5 - "Extraction Helpers"
Cohesion: 0.07
Nodes (40): coerce_value(), ai_fields(), ai_rows(), css_fields(), extraction_schema(), model_fields(), model_rows(), page_text() (+32 more)

### Community 6 - "Catalogue Page"
Cohesion: 0.04
Nodes (57): CataloguePage(), activateBtn(), DrawerList(), TierBadge(), upgradeReason(), CAT_LABEL, CAT_ORDER, popular() (+49 more)

### Community 7 - "Assistant Page UI"
Cohesion: 0.05
Nodes (56): AssistantTurn(), BotGlyph(), Chat(), onKey(), send(), Source, suggestedPrompts(), Thinking() (+48 more)

### Community 8 - "Dataset Detail Page"
Cohesion: 0.07
Nodes (56): ApiTab(), coerceCell(), DatasetDetail(), DatasetDetailPage(), FieldInput(), FormValue, fromForm(), normHeader() (+48 more)

### Community 9 - "DB Models"
Cohesion: 0.07
Nodes (26): Agent, AgentVersion, ApiKey, Connection, ContentItem, Dataset, DatasetRecord, ExecutionEvent (+18 more)

### Community 10 - "SEO Optimizer Agent"
Cohesion: 0.07
Nodes (27): build_meta(), build_title(), _plain(), run(), optimise(), alt_text(), categorize(), chat_answer() (+19 more)

### Community 11 - "Client Creation CLI"
Cohesion: 0.08
Nodes (29): create_client(), platform_admin(), _check_industry(), _check_tz(), create_workspace(), delete_workspace(), get_room(), get_workspace() (+21 more)

### Community 12 - "Content Detail Page"
Cohesion: 0.08
Nodes (51): Avatar(), ContentDetail(), ContentDetailPage(), Counter(), CoverImage(), DetailSkeleton(), FORMAT_META, imagesOf() (+43 more)

### Community 13 - "Runs and Datasets UI"
Cohesion: 0.13
Nodes (42): AssistantPage(), DatasetsPage(), F, Runs(), RunsPage(), AuditPage(), Range, RANGE_MS (+34 more)

### Community 14 - "Agent Routes"
Cohesion: 0.11
Nodes (34): entitled(), activate(), agent_events(), _agent_steps(), agent_types(), _belongs(), catalog(), check_config() (+26 more)

### Community 15 - "Agent Builder and Rooms UI"
Cohesion: 0.08
Nodes (42): Builder(), choose(), NewAgentPage(), ORDER, InstallDialog(), RoomsPage(), SetupChecklist(), AddRow() (+34 more)

### Community 16 - "Agent Registry"
Cohesion: 0.07
Nodes (20): diff_summary(), _html(), normalise(), run(), _prompt(), RewriteOut, run(), rewrite() (+12 more)

### Community 17 - "Config Validation Runtime"
Cohesion: 0.08
Nodes (25): ConfigError, validate_config(), _agent_status(), _audit(), _cancel_requested(), _defer_for_concurrency(), event_row(), execute_run() (+17 more)

### Community 18 - "Connections Delivery"
Cohesion: 0.13
Nodes (20): _check(), deliver(), DeliveryError, _linkedin(), missing_fields(), read_secrets(), record_delivery(), _rest_headers() (+12 more)

### Community 19 - "API Schemas"
Cohesion: 0.08
Nodes (39): ActivateIn, AgentPatch, AgentTestRequest, ApiKeyCreate, Body, ChatMessage, ConnectionPatch, ConnectionWrite (+31 more)

### Community 20 - "CLI Bootstrap"
Cohesion: 0.07
Nodes (16): bootstrap(), create_user(), drain(), ensure_tenant(), install_room_cli(), main(), _run(), migrate() (+8 more)

### Community 21 - "Catalogue Loader"
Cohesion: 0.07
Nodes (21): intent_of(), catalog(), catalog_path(), CatalogEntry, _load(), agent(), _net(), run_agent() (+13 more)

### Community 22 - "Auth Dependencies"
Cohesion: 0.12
Nodes (20): get_settings(), client_ip(), membership_role(), resolve_workspace(), permissions_for(), public_permissions(), User, login() (+12 more)

### Community 23 - "Agent Fetch Helpers"
Cohesion: 0.11
Nodes (17): fetch(), parse_dt(), read_article(), recent(), _mentions(), run(), _detail_links(), _dig() (+9 more)

### Community 24 - "Content Variants"
Cohesion: 0.08
Nodes (16): make_variant(), primary_format(), save_content(), sync_content(), taken_slugs(), variant_body(), variants_from_formats(), FlowItem (+8 more)

### Community 25 - "Outreach Models"
Cohesion: 0.12
Nodes (19): EmailSuppression, OutreachMessage, compose_body(), is_suppressed(), _local_window(), next_send_time(), normalize_email(), outreach_settings() (+11 more)

### Community 26 - "Core Errors"
Cohesion: 0.13
Nodes (24): utcnow(), ApiError, bad_request(), conflict(), forbidden(), not_found(), Tenant, bump() (+16 more)

### Community 27 - "SEO Page Analysis Tools"
Cohesion: 0.12
Nodes (26): google_news_url(), analyze_page(), ai_extract(), _connections(), content_save(), _dataset(), dataset_read(), dataset_upsert() (+18 more)

### Community 28 - "Web Parsing Utils"
Cohesion: 0.09
Nodes (20): _num(), clean_cell(), flatten(), jsonld_entities(), keep_url(), _key(), map_entity(), microdata_entities() (+12 more)

### Community 29 - "DB Engine"
Cohesion: 0.09
Nodes (11): get_engine(), get_session(), init_engine(), new_id(), session_factory(), _sqlite_pragmas(), AuditLog, JobEvent (+3 more)

### Community 30 - "Community 30"
Cohesion: 0.16
Nodes (23): add_suppression(), _approve(), approve_bulk(), approve_message(), ApproveIn, _audit(), BulkApproveIn, edit_message() (+15 more)

### Community 31 - "Community 31"
Cohesion: 0.14
Nodes (19): current_principal(), Principal, require(), _dep(), activity(), change_role(), ensure_memberships(), events_stream() (+11 more)

### Community 32 - "Community 32"
Cohesion: 0.11
Nodes (12): run(), already_done(), default_connections(), load_connections(), next_free_slot(), publish_to(), run_content_publish(), schedule_retry() (+4 more)

### Community 33 - "Community 33"
Cohesion: 0.16
Nodes (15): owned(), paginated(), parse_id(), approve(), delete_content(), get_content(), list_content(), _maybe_resume() (+7 more)

### Community 34 - "Community 34"
Cohesion: 0.11
Nodes (20): stream_events(), agent(), make_tenant(), _net(), new_client(), pipeline(), test_agent_lifecycle_versions_events_and_outputs(), test_approval_step_condition_and_on_error() (+12 more)

### Community 35 - "Community 35"
Cohesion: 0.16
Nodes (21): domain_of(), publisher_from_url(), unwrap(), _dt(), _dt_from_struct(), FeedParseError, parse_gdelt(), parse_hn() (+13 more)

### Community 36 - "Community 36"
Cohesion: 0.14
Nodes (26): AddStepDialog(), COND_OPS, Connector(), DraftStep, IconBtn(), key(), PipelineBuilderPage(), insert() (+18 more)

### Community 37 - "Community 37"
Cohesion: 0.11
Nodes (5): new_fetcher(), set_fetcher_factory(), Fetcher, FetchError, FetchResult

### Community 38 - "Community 38"
Cohesion: 0.17
Nodes (18): _apply_trigger(), approve_run(), cancel_run(), create_pipeline(), delete_pipeline(), get_pipeline(), get_run(), list_pipelines() (+10 more)

### Community 39 - "Community 39"
Cohesion: 0.07
Nodes (29): devDependencies, tailwindcss@4.3.3, @tailwindcss/postcss@4.3.3, @types/node@22.20.5, @types/react@19.3.0, @types/react-dom@19.3.0, typescript@5.9.3, description (+21 more)

### Community 40 - "Community 40"
Cohesion: 0.13
Nodes (27): ConfigInput(), ConnectionCard(), ConnectionDrawer(), ConnectionsPage(), ConnectSite(), DeliveryRow(), DrawerSection(), DrawerState (+19 more)

### Community 41 - "Community 41"
Cohesion: 0.10
Nodes (7): _Content, _Datasets, _Http, LayerFlow, LayerFlowError, _Runner, _Runs

### Community 42 - "Community 42"
Cohesion: 0.13
Nodes (9): run(), field_(), _fill(), install(), _pipeline_step(), Room, _step_name(), trigger_label() (+1 more)

### Community 43 - "Community 43"
Cohesion: 0.12
Nodes (4): apply_retention(), _handle(), main(), Worker

### Community 44 - "Community 44"
Cohesion: 0.16
Nodes (17): answer_chat(), assistant_chat(), create_dataset(), delete_dataset(), delete_record(), _fields(), get_dataset(), import_rows() (+9 more)

### Community 45 - "Community 45"
Cohesion: 0.14
Nodes (14): AgentOutputError, compact_schema(), inline_refs(), resolve(), parse_json(), record_run(), _short_error(), structured() (+6 more)

### Community 46 - "Community 46"
Cohesion: 0.18
Nodes (6): ModelRequestError, ModelResult, ModelUnavailable, ProviderHealth, OllamaProvider, OpenAICompatProvider

### Community 47 - "Community 47"
Cohesion: 0.16
Nodes (16): _reddit_image(), candidates_from_feed_entry(), candidates_from_html(), _from_attrs(), _html_img_candidates(), ImageCandidate, _jsonld_images(), visit() (+8 more)

### Community 48 - "Community 48"
Cohesion: 0.16
Nodes (10): _pk(), _tenant_fk(), upgrade(), upgrade(), _pk(), _stamps(), _tenant_fk(), upgrade() (+2 more)

### Community 49 - "Community 49"
Cohesion: 0.11
Nodes (13): reset_settings_cache(), authed(), client(), db_engine(), make_fetcher(), public_resolver(), _reset_limits(), tenant() (+5 more)

### Community 50 - "Community 50"
Cohesion: 0.11
Nodes (10): constant_time_equals(), decrypt_secret(), encrypt_secret(), _fernet(), hash_token(), new_token(), sign(), sha256() (+2 more)

### Community 51 - "Community 51"
Cohesion: 0.14
Nodes (6): ModelProvider, build_provider(), CircuitBreaker, get_provider(), GuardedProvider, set_provider()

### Community 52 - "Community 52"
Cohesion: 0.16
Nodes (20): DatasetCard(), NewDatasetDialog(), reset(), submit(), STARTER(), FIELD_TYPES, FieldDraft, fromDrafts() (+12 more)

### Community 53 - "Community 53"
Cohesion: 0.17
Nodes (13): Job, claim(), complete(), fail(), heartbeat(), log_event(), queue_stats(), requeue_stale() (+5 more)

### Community 54 - "Community 54"
Cohesion: 0.11
Nodes (22): export_bundle adapter (fallback), PublishAdapter interface, ten_static adapter, webhook adapter, wordpress_rest adapter, Embed widget (widget.js), ISR caching + revalidatePath on publish, Next.js integration guide (+14 more)

### Community 55 - "Community 55"
Cohesion: 0.16
Nodes (8): render_template(), run(), apply(), render_body(), run(), _value(), digest(), run()

### Community 56 - "Community 56"
Cohesion: 0.25
Nodes (14): as_date(), as_number(), categorise(), check(), one(), _compare(), get_field(), passes() (+6 more)

### Community 57 - "Community 57"
Cohesion: 0.18
Nodes (10): coerce_record(), field_map(), parse_sort(), query_records(), record_counts(), record_key(), search_text(), sort_records() (+2 more)

### Community 58 - "Community 58"
Cohesion: 0.23
Nodes (20): check_signature(), create_agent(), create_pipeline(), _days(), make_colleges(), make_platform_admin(), test_agent_types_crud_and_validation(), test_api_keys_scopes_revocation_and_public_endpoints() (+12 more)

### Community 59 - "Community 59"
Cohesion: 0.18
Nodes (12): get_db(), connection_kinds(), create_connection(), create_key(), delete_connection(), deliveries(), list_connections(), list_keys() (+4 more)

### Community 60 - "Community 60"
Cohesion: 0.15
Nodes (4): condition_holds(), _preview(), RunContext, call()

### Community 61 - "Community 61"
Cohesion: 0.15
Nodes (21): PLATFORM.md: platform behind the rooms, Client journey, Honest limits, Roadmap, LayerFlow documentation index, Architecture Decision Records (ADR-001..007), Lead Room guide, Lead Room limits (manual reply marking, no tracking, legal compliance) (+13 more)

### Community 62 - "Community 62"
Cohesion: 0.19
Nodes (12): drop_near_duplicates(), hamming(), _int(), is_open(), media(), normalize_license(), page_images(), parse_openverse() (+4 more)

### Community 63 - "Community 63"
Cohesion: 0.23
Nodes (9): agent_out(), api_key_out(), iso(), _ms(), pipeline_out(), public_run_out(), run_out(), run_summary_out() (+1 more)

### Community 64 - "Community 64"
Cohesion: 0.17
Nodes (11): _agents(), _net(), _pipe(), _run(), _set(), smtp(), test_content_schedule_unschedule_and_publish_tick(), test_lead_room_find_draft_approve_send_followup_unsubscribe() (+3 more)

### Community 65 - "Community 65"
Cohesion: 0.12
Nodes (20): Fact Checker agent, Image Alt-Text Writer agent, comparison_assistant engine, multi_format engine, SEO - Daily articles workflow, Image Finder (image_finder), Quality Gate (quality_gate), SEO Optimizer (seo_optimizer) (+12 more)

### Community 66 - "Community 66"
Cohesion: 0.11
Nodes (12): ChatResult, DatasetRecord, FlowItemInput, LayerFlow, LayerFlowError, LayerFlowOptions, PublicContent, PublicRun (+4 more)

### Community 67 - "Community 67"
Cohesion: 0.11
Nodes (18): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+10 more)

### Community 68 - "Community 68"
Cohesion: 0.13
Nodes (18): Operations Runbook, Alerts (ALERT_WEBHOOK_URL), Backups and restore, Environment configuration reference, Docker Compose services (caddy, web, api, worker, postgres, ollama), /api/v1/health endpoint, Troubleshooting table, Update and rollback procedure (+10 more)

### Community 69 - "Community 69"
Cohesion: 0.12
Nodes (19): Frontend demo mode (no backend), Demo mode (NEXT_PUBLIC_DEMO_MODE), Vercel public demo hosting, Demo workspaces (MarketPulse, CollegeCompass, Executive Narrative), Local development guide, Mock model provider, Offline test suite (mock model, fake network), SQLite dev database (+11 more)

### Community 70 - "Community 70"
Cohesion: 0.12
Nodes (18): Slack connection, Agent lifecycle and versions endpoints, Agent guide (catalogue v2.0.0, 28 agents), Alerts & Digest Sender (notifier), Broken Link Checker agent, Catalogue generated from config/catalog/agents.json, Report Builder agent, Site Crawler agent (+10 more)

### Community 71 - "Community 71"
Cohesion: 0.35
Nodes (17): detect_hardware(), die(), have(), install_ollama(), models_for_tier(), ollama_up(), pull_models(), run_bench() (+9 more)

### Community 72 - "Community 72"
Cohesion: 0.18
Nodes (9): chat(), AgentContext, TenantSnapshot, model_profiles(), resolve_model(), run_agent_inline(), FlakyProvider, test_repair_loop_gives_up() (+1 more)

### Community 73 - "Community 73"
Cohesion: 0.18
Nodes (9): AgentKindInfo, _check_field(), _check_http(), _check_transform(), _copy(), F(), field_of(), _json_setting() (+1 more)

### Community 74 - "Community 74"
Cohesion: 0.13
Nodes (15): Day, dayLabel(), RunsChart(), RunsTooltip(), dependencies, clsx@2.1.1, date-fns@4.4.0, lucide-react@0.577.0 (+7 more)

### Community 75 - "Community 75"
Cohesion: 0.12
Nodes (16): command, environment, ports, volumes, APP_BASE_URL, APP_ENV, ports, ports (+8 more)

### Community 76 - "Community 76"
Cohesion: 0.12
Nodes (17): Content status lifecycle and scheduling endpoints, Custom AI Agent, Leads - Find & email workflow, Fit Filter (data_transform), Lead Finder (lead_finder), Lead Qualifier (custom_llm), Leads dataset, Save Leads (dataset_builder) (+9 more)

### Community 77 - "Community 77"
Cohesion: 0.18
Nodes (13): Which VPS to buy: KVM 4 16GB, DEBIAN_FRONTEND, die(), ok(), say(), set_env(), install.sh script, warn() (+5 more)

### Community 78 - "Community 78"
Cohesion: 0.21
Nodes (6): run(), answer(), item_record(), load_dataset(), run(), _save()

### Community 79 - "Community 79"
Cohesion: 0.19
Nodes (6): dhash(), mock_web(), _json(), make_pdf(), make_png(), route()

### Community 80 - "Community 80"
Cohesion: 0.12
Nodes (16): build, condition, API_INTERNAL_URL, args, context, dockerfile, api, NEXT_TELEMETRY_DISABLED (+8 more)

### Community 82 - "Community 82"
Cohesion: 0.20
Nodes (5): IntegrationSecret, KVState, Session, kv_get(), kv_set()

### Community 83 - "Community 83"
Cohesion: 0.22
Nodes (9): Instagram, Newsletter, problems(), render(), run(), produce(), Scene, schema_for() (+1 more)

### Community 84 - "Community 84"
Cohesion: 0.23
Nodes (7): create_post(), exchange_code(), LinkedInError, member_urn(), refresh(), to_little_text(), _token_request()

### Community 85 - "Community 85"
Cohesion: 0.19
Nodes (3): fact_sentences(), MockProvider, research_pack()

### Community 87 - "Community 87"
Cohesion: 0.14
Nodes (5): ask_assistant(), get_run(), list_content(), run_workflow(), search_dataset()

### Community 88 - "Community 88"
Cohesion: 0.19
Nodes (9): metadata, RootLayout(), viewport, Providers(), Ctx, Kind, Toast, ToastApi (+1 more)

### Community 89 - "Community 89"
Cohesion: 0.15
Nodes (5): College, revalidate, revalidate, Props, revalidate

### Community 90 - "Community 90"
Cohesion: 0.23
Nodes (7): {closure#5}(), {closure#6}(), {closure#7}(), layerflow_get(), layerflow_opts(), layerflow_receive(), layerflow_settings_page()

### Community 91 - "Community 91"
Cohesion: 0.15
Nodes (12): description, name, private, scripts, build, dev, postinstall, start (+4 more)

### Community 92 - "Community 92"
Cohesion: 0.29
Nodes (4): feed(), from_audit(), from_event(), _pts()

### Community 93 - "Community 93"
Cohesion: 0.29
Nodes (6): bare_host(), homepage(), is_excluded(), parse_contacts(), pick_email(), run()

### Community 94 - "Community 94"
Cohesion: 0.17
Nodes (12): OLLAMA_FLASH_ATTENTION, OLLAMA_KEEP_ALIVE, OLLAMA_KV_CACHE_TYPE, OLLAMA_MAX_LOADED_MODELS, OLLAMA_NUM_PARALLEL, environment, image, mem_limit (+4 more)

### Community 95 - "Community 95"
Cohesion: 0.17
Nodes (11): compilerOptions, declaration, lib, module, moduleResolution, outDir, rootDir, skipLibCheck (+3 more)

### Community 97 - "Community 97"
Cohesion: 0.24
Nodes (5): claims_of(), ClaimVerdict, deterministic(), run(), Verdicts

### Community 98 - "Community 98"
Cohesion: 0.22
Nodes (3): login(), test_login_me_logout(), test_reviewer_cannot_change_workspace()

### Community 99 - "Community 99"
Cohesion: 0.18
Nodes (10): name, services, x-app-env, ARTIFACTS_DIR, BACKUP_DIR, DATABASE_URL, FETCH_CACHE_DIR, OLLAMA_BASE_URL (+2 more)

### Community 100 - "Community 100"
Cohesion: 0.29
Nodes (11): logging, logging, driver, options, logging, max-file, max-size, logging (+3 more)

### Community 101 - "Community 101"
Cohesion: 0.18
Nodes (11): POSTGRES_DB, POSTGRES_PASSWORD, POSTGRES_USER, command, environment, image, mem_limit, restart (+3 more)

### Community 102 - "Community 102"
Cohesion: 0.18
Nodes (11): Channels and app connections guide, Discord connection, Email (SMTP) connection, Ghost connection, LinkedIn connection, REST API connection, Telegram connection, X (Twitter) connection (+3 more)

### Community 103 - "Community 103"
Cohesion: 0.27
Nodes (5): _do_run(), run_migrations_offline(), run_migrations_online(), _url(), Base

### Community 105 - "Community 105"
Cohesion: 0.24
Nodes (4): FactOut, NumberOut, ResearchOut, synthesize()

### Community 106 - "Community 106"
Cohesion: 0.40
Nodes (8): add(), ask(), esc(), fmt(), inline(), md(), suggestions(), tableHtml()

### Community 107 - "Community 107"
Cohesion: 0.20
Nodes (10): command, depends_on, env_file, image, mem_limit, restart, volumes, postgres (+2 more)

### Community 108 - "Community 108"
Cohesion: 0.22
Nodes (9): ADR-001 Postgres table queue, ADR-006 Tenant-scoped data model, tenant_id scoping via shared dependency, ADR-007 Multi-client agent platform, Fixed catalog of agent types, Pipelines (ordered steps, FlowItem), Real-time assistant bypassing job queue, Workspaces (X-Workspace header) (+1 more)

### Community 109 - "Community 109"
Cohesion: 0.20
Nodes (10): LayerFlow Platform API reference, Dashboard API (/api/v1), Memberships and roles, Public execution API (runs:write), Quotas and error codes, SSE events stream, X-Workspace active workspace header, Plans and entitlements (free to enterprise) (+2 more)

### Community 110 - "Community 110"
Cohesion: 0.31
Nodes (10): Outreach endpoints and message statuses, Daily cap, pacing and send window, Follow-up Picker (followup_picker), Follow-up Writer (outreach_writer step 2), Leads - Follow-ups workflow, Human approval before any email, Outreach Writer (outreach_writer), Lead Room safeguards (+2 more)

### Community 111 - "Community 111"
Cohesion: 0.22
Nodes (6): POST(), runtime, validSignature(), app, crypto, express

### Community 112 - "Community 112"
Cohesion: 0.27
Nodes (7): API, askAssistant(), getPosts(), getRecords(), LayerFlowPost, LayerFlowRecord, lf()

### Community 113 - "Community 113"
Cohesion: 0.31
Nodes (4): ghost_token(), test_markdown_is_safe_and_ghost_token_shape(), anchor(), main()

### Community 114 - "Community 114"
Cohesion: 0.22
Nodes (9): depends_on, environment, image, mem_limit, ports, restart, volumes, DOMAIN (+1 more)

### Community 115 - "Community 115"
Cohesion: 0.36
Nodes (6): _envelope(), install_error_handlers(), _api_error(), _http_error(), _unhandled(), _validation()

### Community 116 - "Community 116"
Cohesion: 0.46
Nodes (8): healthcheck, interval, retries, start_period, test, timeout, healthcheck, healthcheck

### Community 117 - "Community 117"
Cohesion: 0.25
Nodes (8): worker, command, env_file, image, mem_limit, restart, stop_grace_period, volumes

### Community 118 - "Community 118"
Cohesion: 0.25
Nodes (8): volumes, artifacts, backups, cache, caddy_config, caddy_data, ollama_models, pgdata

### Community 120 - "Community 120"
Cohesion: 0.48
Nodes (7): environment, ARTIFACTS_DIR, BACKUP_DIR, DATABASE_URL, FETCH_CACHE_DIR, OLLAMA_BASE_URL, environment

### Community 121 - "Community 121"
Cohesion: 0.52
Nodes (6): cleanup(), die(), kill_tree(), port_busy(), say(), dev.sh script

### Community 122 - "Community 122"
Cohesion: 0.29
Nodes (6): Agent roster (48 agents), Anetazo Agents product, Anetazo 90-Second Company Film, Brand look and feel (palette, type, motion), 30s and 15s cutdowns, Scene-by-scene storyboard

### Community 125 - "Community 125"
Cohesion: 0.47
Nodes (3): _inline(), to_html(), flush()

### Community 126 - "Community 126"
Cohesion: 0.33
Nodes (6): ADR-003 Deterministic orchestration, model_runs logging, Article state machine (no-LLM orchestrator A0), ADR-004 Human approval gate, review_actions (approve/reject/request_revision), Roles: owner, editor, reviewer

### Community 127 - "Community 127"
Cohesion: 0.33
Nodes (5): buildCommand, framework, installCommand, outputDirectory, $schema

### Community 128 - "Community 128"
Cohesion: 0.50
Nodes (4): isGroup(), Sidebar(), isActive(), link()

### Community 129 - "Community 129"
Cohesion: 0.40
Nodes (5): scripts, build, dev, start, typecheck

### Community 130 - "Community 130"
Cohesion: 0.40
Nodes (5): ADR-002 Ollama default provider, MockProvider, ModelProvider interface, OllamaProvider, OpenAICompatProvider

### Community 131 - "Community 131"
Cohesion: 0.80
Nodes (4): cleanup(), log(), psql_admin(), restore_check.sh script

### Community 134 - "Community 134"
Cohesion: 1.00
Nodes (3): log(), prune(), backup.sh script

## Knowledge Gaps
- **69 isolated node(s):** `layerflow`, `RFC-4180`, `Pipelines (ordered steps, FlowItem)`, `ADR-005 Publishing adapters`, `ISR caching + revalidatePath on publish` (+64 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1033 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **23 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `get_settings()` connect `Auth Dependencies` to `Content Monitor Agent`, `Assistant Backend`, `Config Validation Runtime`, `Connections Delivery`, `CLI Bootstrap`, `Catalogue Loader`, `Outreach Models`, `DB Engine`, `Community 31`, `Community 34`, `Community 37`, `Community 43`, `Community 45`, `Community 50`, `Community 51`, `Community 63`, `Community 72`, `Community 81`, `Community 84`, `Community 103`, `Community 104`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._
- **Are the 108 inferred relationships involving `Principal` (e.g. with `activate()` and `agent_events()`) actually correct?**
  _`Principal` has 108 INFERRED edges - model-reasoned connections that need verification._
- **What connects `layerflow`, `RFC-4180`, `Pipelines (ordered steps, FlowItem)` to the rest of the system?**
  _69 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Activity Page UI` be split into smaller, more focused modules?**
  _Cohesion score 0.03878930355568616 - nodes in this community are weakly interconnected._
- **Why does `Tenant` connect `Core Errors` to `Assistant Backend`, `DB Models`, `Client Creation CLI`, `Agent Routes`, `Config Validation Runtime`, `Connections Delivery`, `CLI Bootstrap`, `Catalogue Loader`, `Auth Dependencies`, `Outreach Models`, `SEO Page Analysis Tools`, `Community 30`, `Community 31`, `Community 32`, `Community 33`, `Community 34`, `Community 42`, `Community 43`, `Community 44`, `Community 45`, `Community 49`, `Community 59`, `Community 63`, `Community 64`, `Community 72`, `Community 78`, `Community 82`?**
  _High betweenness centrality (0.025) - this node is a cross-community bridge._
- **Should `Clients Page UI` be split into smaller, more focused modules?**
  _Cohesion score 0.04760505436379665 - nodes in this community are weakly interconnected._
- **Why does `OllamaProvider` connect `Community 46` to `Community 137`, `Community 51`?**
  _High betweenness centrality (0.013) - this node is a cross-community bridge._