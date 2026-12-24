import json,re,sys,urllib.request,concurrent.futures as cf
slugs="""gitlab remotecom deel oysterhr papayaglobal hotjar buffer toggl elastic mozilla duckduckgo wikimedia canonical 1password sourcegraph hashicorp grafanalabs airtable netlify vercel stripe coinbase kraken gemini bitgo consensys chainalysis okx bybit cryptocom upwork toptal turing andela crossover lemonio bairesdev zoominfo dialpad fullscript samsara figma asana dropbox discord reddit pinterest robinhood affirm brex mercury gusto lattice rippling remote-com safetywing wise transferwise monzo revolut checkout n26 trustpilot typeform miro canva atlassian zapier automattic ghost wpengine pantheon acquia contentful sanity strapi storyblok prismic webflow framer squarespace shopify bigcommerce commercetools algolia meilisearch typesense mongodb cockroachlabs planetscale neon supabase appwrite redpanda confluent databricks snowflake dbtlabs fivetran airbyte segment mixpanel amplitude heap fullstory logrocket sentry datadog newrelic pagerduty opsgenie splunk sumologic honeycomb launchdarkly split optimizely statsig posthog rudderstack customerio braze iterable sendgrid twilio vonage bandwidth messagebird sinch infobip telnyx plivo ringcentral zoom loom calendly doodle clickup monday notion coda airtable smartsheet wrike teamwork basecamp hubspot intercom drift gong outreach salesloft apollo lemlist close pipedrive freshworks zendesk helpscout gorgias kustomer gladly assembled hellosign docusign pandadoc ironclad lawgeex clio filevine mycase themis assurance sapling bamboohr namely zenefits justworks trinet paychex adp ceridian dayforce workday ukg kronos deputy homebase when-i-work 7shifts connecteam sling humanity shiftboard hotschedules planday quinyx papaya wiise remofirst velocity-global globalization-partners multiplier rivermate localyze atlas-tech boundlesshq skuad letsdeel safeguard-global mindrift appen telus-ai-community toloka scale-ai surge-ai invisible datacurve outlier alignerr labelbox snorkel cohere anthropic openai mistral huggingface runway stability perplexity glean writer jasper copyai tome gamma harvey hebbia sierra decagon cresta observe-ai uniphore replit cursor codeium tabnine sourcegraph warp linear height shortcut jira-align pendo walkme whatfix appcues userpilot chameleon userflow""".split()
slugs=list(dict.fromkeys(slugs))
pat=re.compile(r'\b(qa|sdet|quality assurance|quality engineer|test automation|automation (test|qa|engineer)|software test|test engineer|qe\b|tester)',re.I)
def get(u):
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=12); return json.loads(r.read())
    except Exception: return None
def job(s):
    out=[]
    d=get(f'https://boards-api.greenhouse.io/v1/boards/{s}/jobs')
    if d:
        for j in d.get('jobs',[]):
            if pat.search(j['title']): out.append(('GH',s,j['title'],j['location']['name'],j['absolute_url'],j.get('updated_at','')[:10]))
    d=get(f'https://api.lever.co/v0/postings/{s}?mode=json')
    if isinstance(d,list):
        for j in d:
            if pat.search(j['text']): out.append(('LV',s,j['text'],j.get('categories',{}).get('location',''),j['hostedUrl'],''))
    d=get(f'https://api.ashbyhq.com/posting-api/job-board/{s}')
    if d:
        for j in d.get('jobs',[]):
            if pat.search(j['title']): out.append(('AS',s,j['title'],j.get('location','')+(' [remote]' if j.get('isRemote') else ''),j['jobUrl'],''))
    d=get(f'https://apply.workable.com/api/v1/widget/accounts/{s}')
    if d:
        for j in d.get('jobs',[]):
            if pat.search(j['title']): out.append(('WK',s,j['title'],(j.get('city') or '')+' '+(j.get('country') or ''),j['url'],''))
    return out
res=[]
with cf.ThreadPoolExecutor(16) as ex:
    for r in ex.map(job,slugs): res+=r
json.dump(res,open('ats.json','w'))
print(len(slugs),'slugs',len(res),'matches')

# NOTES (2026-10-18)
# Scans public ATS APIs (Greenhouse, Lever, Ashby, Workable) for QA-ish titles across a list of company slugs.
# Run: PYTHONIOENCODING=utf8 python ats_scan.py   (writes ats.json; cross-check the URLs against data/job-tracker.md).
# Slug lists used 2026-10-18: ~1000 guesses, hit rate low (~1 usable role per 100 slugs). Replace `slugs` with companies from
# Himalayas/Wellfound/Remote Rocketship or web-search results for better yield.
# WARNING: the Workable widget endpoint is rate-limited per IP. Scanning ~500 slugs triggered HTTP 429 on apply.workable.com
# for the browser too (blocked Workable job pages for a while). Drop the Workable call or add sleeps if rerunning.
