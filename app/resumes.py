"""Deterministic, factual resume and cover-letter writer (no outbound requests)."""
from .models import Resume, Profile, Opportunity


def compose_resume(resume: Resume, profile: Profile, opportunity: Opportunity) -> tuple[str, str]:
    """Only facts explicitly entered by the applicant are written as facts."""
    def section(label, entries):
        return '\n## ' + label + '\n' + ('\n'.join('- '+str(x) for x in entries) if entries else '- 미입력 — 제출 전에 보완하세요')

    doc = f'# {resume.full_name} | {resume.headline or "이력서"}\n\n'
    doc += f'연락 이메일: {resume.contact_email}\n'
    if resume.contact_phone:
        doc += f'연락처: {resume.contact_phone}\n'
    doc += '\n> 지원 대상: '+opportunity.title+' (맞춤 초안 · 외부 미제출)\n'
    doc += '\n## 자기소개\n'+(resume.summary or '자기소개 미입력 — 제출 전에 보완하세요')+'\n'
    doc += section('보유 기술', profile.skills)
    doc += section('실제 보유 자격증', profile.certifications)
    doc += section('경력', resume.experience)
    doc += section('학력', resume.education)
    doc += section('관련 프로젝트', resume.projects)
    doc += '\n\n*사용자가 확인한 사실만 포함해야 합니다. AI가 학력·경력을 임의로 생성하지 않습니다.*'
    strengths = ', '.join(profile.skills[:6]) if profile.skills else '이력서에 기재한 경험'
    letter = (f'# {opportunity.title} 지원 동기 (초안)\n\n'
              f'안녕하세요. {resume.full_name}입니다. {opportunity.title} 직무에 관심이 있어 지원을 준비하고 있습니다.\n\n'
              f'제가 제공한 역량은 {strengths}입니다. 해당 직무와 연결되는 구체적인 수행 사례와 성과를 아래에 직접 추가하겠습니다.\n\n'
              f'- [관련된 실제 업무 사례를 입력하세요]\n'
              f'- [지원 동기와 회사에 기여할 수 있는 점을 확인해 작성하세요]\n\n'
              f'지원서와 개인정보의 제출 여부는 제가 직접 검토하고 결정하겠습니다.\n\n'
              f'*기계가 만든 미제출 초안입니다. 기업명·경력·자격 요건을 제출 전에 확인하세요.*')
    return doc, letter
