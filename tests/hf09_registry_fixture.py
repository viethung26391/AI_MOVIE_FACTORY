"""Expected V7.5 registry membership from the HF08 release; update deliberately on a version change."""
EXPECTED_PRODUCTION = frozenset(('LuoJiangYong/muse-video-skill', 'masonmosen/muse-video-prompt-skill', 'sonlovinbot-team/Muse-animated-short-film', 'dichenxiang/muse-video-prompt', 'corporealinc/muse-video-master-skill', 'dunkeyyfong/ai-film-director', 'svenkatreddy/universal-video-skills', 'apimodels/muse-video-prompts', 'imagineVid/Awesome-muse-video-prompts-and-skills', 'duclm1x1/Muse-Chat-MCP', 'macsur/muse-video-make', 'AokiFish/museai-video', 'siri2moon/moonreel', 'toosielu/muse-idea-to-short'))
EXPECTED_DEVELOPMENT = frozenset(('huwanbin/Muse-Canvas', 'magicwand1993/muse-studio', 'useapi/muse-api', 'win4r/MuseAI-Skills', 'lachinhan/hosiflow-studio', 'bynne2602/museflow', 'lynbyte/muse-gateway', 'calesthio/generative-media-skills'))

def assert_registry_rows(rows, expected):
    actual = [r['repo'] for r in rows]
    assert len(actual) == len(set(actual)), 'Duplicate repository'
    assert set(actual) == expected, {'missing': sorted(expected-set(actual)), 'unexpected': sorted(set(actual)-expected)}
    for r in rows:
        assert r['url'] == 'https://github.com/' + r['repo']
        assert isinstance(r['roles'], list) and r['roles']
        assert isinstance(r['entrypoints'], list) and r['entrypoints']
