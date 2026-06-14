from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
import uuid

from .. import models, schemas
from ..database import get_db

router = APIRouter(
    prefix="/api/community",
    tags=["Community"],
    responses={404: {"description": "Not found"}},
)

def get_current_user_id(db: Session) -> UUID:
    user = db.query(models.UserAccount).filter(models.UserAccount.email == "test@test.com").first()
    if not user:
        raise HTTPException(status_code=401, detail="Test user not found")
    return user.user_id

@router.get("/dashboard", response_model=schemas.CommunityDashboardResponse)
def get_dashboard(db: Session = Depends(get_db)):
    user_id = get_current_user_id(db)

    # 내가 참여 중인 스터디 조회
    my_group_memberships = db.query(models.StudyGroupMember).filter(
        models.StudyGroupMember.member_id == user_id
    ).all()
    my_group_ids = [membership.group_id for membership in my_group_memberships]

    my_groups_db = db.query(models.StudyGroup).filter(models.StudyGroup.id.in_(my_group_ids)).all()

    my_groups = [
        schemas.MyGroup.from_orm(g) for g in my_groups_db
    ]

    # 모든 스터디 조회 (UserAccount 조인)
    all_groups_db = db.query(models.StudyGroup, models.UserAccount.nickname).join(
        models.UserAccount, models.StudyGroup.leader_id == models.UserAccount.user_id
    ).all()

    available_groups = []
    for group, leader_nickname in all_groups_db:
        group_data = schemas.AvailableGroup(
            id=group.id,
            subject=group.subject,
            week=group.week,
            concept=group.concept,
            leader=leader_nickname,
            currentCount=group.current_count,
            maxCount=group.max_count,
            time=group.time,
            location=group.location,
            isConfirmed=(group.current_count >= 5) # isConfirmed는 여기서 계산
        )
        available_groups.append(group_data)

    return schemas.CommunityDashboardResponse(
        my_groups=my_groups,
        available_groups=available_groups
    )


@router.post("/groups")
def create_group(group_data: schemas.StudyGroupCreate, db: Session = Depends(get_db)):
    user_id = get_current_user_id(db)

    # 그룹 생성
    new_group = models.StudyGroup(
        id=uuid.uuid4(),
        leader_id=user_id,
        **group_data.dict()
    )
    db.add(new_group)
    db.flush() # new_group.id를 가져오기 위해 flush

    # 방장을 멤버 테이블에도 자동 추가
    new_membership = models.StudyGroupMember(
        id=uuid.uuid4(),
        group_id=new_group.id,
        member_id=user_id
    )
    db.add(new_membership)
    db.commit()

    return {"message": "스터디가 성공적으로 개설되었습니다.", "group_id": str(new_group.id)}


@router.post("/groups/{group_id}/apply")
def apply_to_group(group_id: UUID, db: Session = Depends(get_db)):
    user_id = get_current_user_id(db)

    # 이미 참여 중인지 확인
    existing_membership = db.query(models.StudyGroupMember).filter(
        models.StudyGroupMember.group_id == group_id,
        models.StudyGroupMember.member_id == user_id
    ).first()

    if existing_membership:
        raise HTTPException(status_code=400, detail="이미 참여 중인 스터디입니다.")

    group = db.query(models.StudyGroup).filter(models.StudyGroup.id == group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="스터디 그룹을 찾을 수 없습니다.")

    if group.current_count >= group.max_count:
        raise HTTPException(status_code=400, detail="스터디 인원이 가득 찼습니다.")

    # 참여 처리
    new_membership = models.StudyGroupMember(
        id=uuid.uuid4(),
        group_id=group_id,
        member_id=user_id
    )
    db.add(new_membership)

    group.current_count += 1
    
    db.commit()

    return {"message": "스터디 참여가 완료되었습니다."}
