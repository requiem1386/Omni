from ai_engine.ml.services.intent_intelligence import IntentIntelligenceService

service = IntentIntelligenceService()

tests = [
    "سلام، حالت چطوره؟",
    "ممنون",
    "برای من یک برنامه پایتون بنویس",
    "تحقیق کن و سپس یک پست لینکدین درباره نتایج آماده کن",
    "این گزارش را تحلیل کن و نمودار فروش را رسم کن",
    "Search online for recent AI papers and summarize the findings.",
    "هر شب به صورت خودکار از فایل های پروژه پشتیبان گیری کن",
    "Write a Python script to organize files and then schedule it to run every night.",
    "این متن را به انگلیسی ترجمه کن",
    "تحقیق کن و نتایج را خلاصه کن و برای مدیر ایمیل بفرست",
]

for item in tests:
    result = service.analyze(item)

    print("\n" + "=" * 70)
    print("TEXT:", item)
    print("PRIMARY:", result["primary_intent"])
    print("CONFIDENCE:", round(result["primary_confidence"], 4))
    print("AMBIGUOUS:", result["is_ambiguous"])
    print("CLARIFICATION:", result["requires_clarification"])
    print("CONVERSATIONAL:", result["is_conversational"])
    print("MULTI INTENT:", result["potential_multi_intent"])
    print("MULTI TASK:", result["potential_multi_task"])
    print("WORKFLOW CANDIDATE:", result["is_candidate_workflow"])
    print("STRUCTURE:", result["request_structure"])

print("\nALL INTELLIGENCE V2 TESTS COMPLETED")
