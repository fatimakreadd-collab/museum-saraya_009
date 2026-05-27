# -*- coding: utf-8 -*-
"""
المرشد الذكي لمتحف السرايا الحمراء — النسخة المحدّثة
Smart AI Guide using NLP — TF-IDF + Cosine Similarity

التحديثات في هذه النسخة:
1. يدعم البحث بالعربية والإنجليزية في نفس الفهرس
2. الكلمات المفتاحية (keywords) تُستخدم للبحث الداخلي فقط، ولا تُعرض للمستخدم
3. عند عدم وجود نتيجة، يُرجع رسالة محدّدة من السيرفر
"""

import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from data import ITEMS


# ═══════════════════════════════════════════════════════════════
# 1) معالجة النص (Arabic + English Text Preprocessing)
# ═══════════════════════════════════════════════════════════════

# كلمات شائعة بالعربية + الإنجليزية — نحذفها لأنها ما تساعد بالبحث
STOP_WORDS = {
    # عربية
    "في", "من", "إلى", "على", "عن", "مع", "هذا", "هذه", "ذلك", "تلك",
    "هو", "هي", "هم", "أن", "إن", "كان", "كانت", "يكون", "تكون",
    "ما", "ماذا", "متى", "أين", "كيف", "لماذا", "وين", "اش", "إيش",
    "اللي", "التي", "الذي", "و", "أو", "ثم", "لكن", "بل",
    "كل", "بعض", "غير", "مثل", "كما", "أيضا", "حتى",
    "لا", "ليس", "ليست", "لم", "لن", "قد", "قال", "قالت",
    "أنا", "نحن", "أنت", "أنتم", "هؤلاء",
    # إنجليزية
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "of", "in", "on", "at", "to", "for", "with", "by", "from", "as",
    "and", "or", "but", "if", "then", "so", "that", "this", "these",
    "those", "i", "you", "he", "she", "it", "we", "they", "what", "which",
    "who", "when", "where", "why", "how", "can", "could", "would", "should",
    "do", "does", "did", "have", "has", "had", "will", "shall", "may", "might",
    "very", "much", "more", "most", "some", "any", "all", "no", "not",
    "where's", "wheres", "tell", "me", "about",
}


def normalize_arabic(text):
    """
    تطبيع النص العربي:
    - إزالة التشكيل (الحركات)
    - توحيد الألف (أ، إ، آ → ا)
    - توحيد التاء المربوطة (ة → ه)
    - توحيد الياء (ى → ي)
    """
    if not text:
        return ""
    # إزالة التشكيل
    text = re.sub(r'[\u064B-\u0652\u0670]', '', text)
    # توحيد الألف
    text = re.sub(r'[إأآا]', 'ا', text)
    # توحيد التاء المربوطة
    text = text.replace('ة', 'ه')
    # توحيد الياء
    text = text.replace('ى', 'ي')
    # إزالة الرموز الزائدة (نحافظ على الحروف العربية والإنجليزية والأرقام)
    text = re.sub(r'[^\w\s]', ' ', text)
    # تقليل المسافات
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def light_stem(word):
    """
    Stemming بسيط: نشيل أداة التعريف (ال) والسوابق الشائعة من بداية الكلمة العربية.
    - "النيزك" → "نيزك"
    - "والإمبراطور" → "امبراطور"
    """
    if len(word) <= 3:
        return word
    # نشيل "ال" "وال" "بال" "كال" "فال" من البداية
    prefixes = ["وال", "بال", "كال", "فال", "ال"]
    for p in prefixes:
        if word.startswith(p) and len(word) > len(p) + 2:
            return word[len(p):]
    return word


def clean_text(text):
    """تنظيف النص: تطبيع + حذف الكلمات الشائعة + stemming خفيف"""
    text = normalize_arabic(text.lower())
    words = text.split()
    # نحذف الكلمات الشائعة ثم نطبق stemming
    words = [light_stem(w) for w in words if w not in STOP_WORDS and len(w) > 1]
    return " ".join(words)


# ═══════════════════════════════════════════════════════════════
# 2) فئة المرشد الذكي (Smart Guide Class)
# ═══════════════════════════════════════════════════════════════

class SmartGuide:
    """
    المرشد الذكي للمتحف.
    
    يبني فهرس واحد يحتوي على الاسم والوصف والكلمات المفتاحية بالعربية + الإنجليزية،
    حتى يتمكن من البحث بأي لغة يكتبها المستخدم.
    """

    def __init__(self):
        self.items = ITEMS
        self.vectorizer = None
        self.matrix = None
        self.documents = []
        self._build_index()

    def _build_document(self, item):
        """
        نبني نصاً كاملاً لكل قطعة يشمل:
        - الاسم العربي + الإنجليزي (مكرر 3 مرات لرفع وزنه)
        - الكلمات المفتاحية (مكررة مرتين) ← داخلي، لا يُعرض للمستخدم
        - القسم والقاعة بالعربية + الإنجليزية
        - الوصف بالعربية + الإنجليزية
        التكرار يعطي وزن أكبر للحقول المهمة.
        """
        name = item.get("name", "")
        name_en = item.get("name_en", "")
        keywords = " ".join(item.get("keywords", []))  # داخلي — للبحث فقط
        section = item.get("section", "")
        section_en = item.get("section_en", "")
        hall = item.get("hall", "")
        hall_en = item.get("hall_en", "")
        desc = item.get("description", "")
        desc_en = item.get("description_en", "")
        item_type = item.get("type", "")
        type_en = item.get("type_en", "")

        # نص مدمج بأوزان (تكرار = وزن أعلى)
        combined = (
            f"{name} {name} {name} "
            f"{name_en} {name_en} {name_en} "
            f"{keywords} {keywords} "
            f"{item_type} {type_en} "
            f"{section} {section_en} "
            f"{hall} {hall_en} "
            f"{desc} {desc_en}"
        )
        return clean_text(combined)

    def _build_index(self):
        """بناء فهرس TF-IDF لكل قطع المتحف."""
        # 1) نحول كل قطعة إلى نص نظيف
        self.documents = [self._build_document(item) for item in self.items]

        # 2) ننشئ TF-IDF Vectorizer
        # ngram_range=(1,2) يعني نأخذ كلمات مفردة + ثنائيات (bi-grams) لتحسين الدقة
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=1,
            sublinear_tf=True,
        )

        # 3) نحول النصوص إلى مصفوفة أرقام (sparse matrix)
        self.matrix = self.vectorizer.fit_transform(self.documents)

        # 4) نحفظ أسماء القطع منظفة (عربي + إنجليزي) لاستخدامها في تعزيز التطابق
        self.normalized_names = [
            clean_text(f"{item.get('name','')} {item.get('name_en','')}")
            for item in self.items
        ]

    def search(self, query, top_k=3, min_score=0.05):
        """
        البحث عن إجابة سؤال المستخدم.
        
        المدخلات:
            query: سؤال المستخدم (عربي أو إنجليزي)
            top_k: عدد النتائج المطلوبة
            min_score: أقل درجة تشابه مقبولة
        
        المخرجات:
            قائمة من (item, score) مرتبة من الأعلى للأقل
        """
        if not query or not query.strip():
            return []

        # 1) ننظف سؤال المستخدم
        cleaned_query = clean_text(query)
        if not cleaned_query:
            return []

        # 2) نحوّله إلى متجه باستخدام نفس الـ Vectorizer
        query_vec = self.vectorizer.transform([cleaned_query])

        # 3) نحسب التشابه (Cosine Similarity) بين السؤال وكل القطع
        similarities = cosine_similarity(query_vec, self.matrix)[0]

        # 3.1) تعزيز التطابق: لو كلمة من السؤال موجودة في اسم القطعة، نزود نقاطها
        query_words = set(cleaned_query.split())
        for i, name in enumerate(self.normalized_names):
            name_words = set(name.split())
            common = query_words & name_words
            if common:
                # نضيف 0.15 لكل كلمة مطابقة في الاسم
                boost = 0.15 * len(common)
                similarities[i] += boost

        # 4) نرتب النتائج من الأعلى للأقل
        sorted_indices = np.argsort(similarities)[::-1]

        # 5) نأخذ أفضل top_k نتائج فوق الحد الأدنى
        results = []
        for idx in sorted_indices[:top_k]:
            score = float(similarities[idx])
            if score >= min_score:
                results.append((self.items[idx], score))

        return results


# ═══════════════════════════════════════════════════════════════
# 3) اختبار سريع
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    guide = SmartGuide()

    test_questions = [
        "وين نلقى سبتيموس سيفيروس؟",
        "Where is the Wan Muhuggiag mummy?",
        "الصدرة الليبية",
        "Omar Mukhtar weapons",
        "النيزك",
        "البيت الغدامسي",
        "Where is the cafe?",
    ]

    print("=" * 60)
    print("اختبار المرشد الذكي (عربي + إنجليزي)")
    print("=" * 60)

    for q in test_questions:
        print(f"\n❓ {q}")
        results = guide.search(q, top_k=1)
        if results:
            item, score = results[0]
            print(f"   ✅ {item['name']} / {item['name_en']}")
            print(f"      الطابق: {item['floor']} | درجة التطابق: {score:.2%}")
        else:
            print(f"   ❌ المعلومة غير متوفرة")
