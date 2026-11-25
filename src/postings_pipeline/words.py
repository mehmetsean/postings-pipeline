COMPANY_STEMS = (
    "Alder", "Brightmoor", "Cinder", "Dunmere", "Elmstead", "Fairhollow",
    "Glenwick", "Harrowgate", "Ironvale", "Juniper Bay", "Kestrel", "Larkfield",
    "Marrowby", "Northcote", "Oakhurst", "Pinewick", "Quillon", "Redfern",
    "Stonebridge", "Thornley",
)  # fmt: skip
COMPANY_KINDS = (
    "Works", "Labs", "Systems", "Partners", "Logistics", "Analytics", "Foods",
    "Energy", "Retail", "Health",
)  # fmt: skip
TITLE_AREAS = (
    "Billing", "Payroll", "Supply", "Pricing", "Revenue", "Inventory",
    "Planning", "Treasury", "Reporting", "Procurement",
)  # fmt: skip
TITLE_ROLES = (
    "Analyst", "Engineer", "Manager", "Specialist", "Coordinator", "Developer",
    "Scientist", "Architect", "Administrator", "Consultant", "Associate",
    "Planner", "Controller", "Buyer", "Trainer", "Designer", "Researcher",
    "Programmer", "Strategist", "Technician", "Estimator", "Advisor",
    "Operator", "Modeler", "Tester",
)  # fmt: skip

COMPANIES = tuple(f"{s} {k}" for s in COMPANY_STEMS for k in COMPANY_KINDS)
TITLES = tuple(f"{a} {r}" for a in TITLE_AREAS for r in TITLE_ROLES)

CHANGE_WORDS = ("Global", "Regional", "Digital", "Interim", "Group", "Division")

LOCATIONS = (
    "Austin, TX", "Denver, CO", "Chicago, IL", "Boston, MA", "Seattle, WA",
    "Atlanta, GA", "Portland, OR", "Raleigh, NC", "Madison, WI",
    "Pittsburgh, PA", "Toronto, ON", "London, UK",
)  # fmt: skip

SKILLS = (
    "python", "sql", "excel", "tableau", "power bi", "dbt", "airflow", "spark",
    "pandas", "r", "java", "go", "typescript", "react", "docker", "kubernetes",
    "terraform", "aws", "azure", "gcp", "snowflake", "postgres", "mysql",
    "jira", "sap", "oracle", "linux", "git", "statistics", "forecasting",
    "etl", "looker", "databricks", "kafka", "flask", "django",
)  # fmt: skip

FILLERS = (
    ("Our team meets every Monday to plan the week.",
     "Our group meets every Monday to set the week."),
    ("You partner with people from finance and operations.",
     "You work with people from finance and operations."),
    ("We keep meetings short and write decisions down.",
     "We keep calls short and write decisions down."),
    ("New teammates get a mentor for their first three months.",
     "New teammates get a buddy for their first three months."),
    ("The team ships small changes and reviews each one.",
     "The team ships small updates and reviews each one."),
    ("We value clear writing and careful checking of numbers.",
     "We value plain writing and careful checking of numbers."),
    ("Every quarter we pick one process and make it simpler.",
     "Every quarter we choose one process and make it simpler."),
    ("Reports go to managers who read them each morning.",
     "Reports go to leads who read them each morning."),
    ("We share what we learn in a short note every Friday.",
     "We share what we learn in a brief note every Friday."),
    ("Data comes from several systems and needs care.",
     "Data comes from a few systems and needs care."),
    ("You own your work from the first idea to the last check.",
     "You own your work from the first idea to the final check."),
    ("Training days are paid and planned a year ahead.",
     "Training days are paid and planned a year early."),
)  # fmt: skip

INTROS = (
    "{company} is hiring a {title} in {location}.",
    "Join {company} as a {title}, based in {location}.",
    "{company} has an opening for a {title} in {location}.",
)

CLOSINGS = (
    "Send your application and we reply within two weeks.",
    "Apply with a short note about a project you finished.",
    "We read every application and answer each one.",
)

BOILERPLATE = (
    "Apply early because we read applications as they arrive.",
    "This opening may close before the date shown above.",
    "Applications are reviewed in the order they arrive.",
)
