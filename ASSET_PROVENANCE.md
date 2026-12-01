# 이미지와 소리 출처

## 5차원 엔딩 컷신

관제창 파괴부터 실험 의자의 1인칭 시점까지 실사풍 컷 8장을 OpenAI 내장 ImageGen으로 만들었습니다. [생성 프롬프트](assets/ending/prompts.md)에 인물과 장면의 참고 자료를 기록했습니다. 직접 합성한 효과음과 자막을 붙여 편집했고, `python tools/pack_intro.py <영상 경로> --ending --ffmpeg <FFmpeg 경로>`로 게임 내 프레임과 오디오를 제작했습니다.

## 격리시설 벽·레이저·폭탄과 시작 컷신

내장 ImageGen으로 콘크리트 보안 벽, 레이저 빔, 폭탄 및 폭발 이미지를 제작했습니다. [에셋](assets/hazards) · [생성 프롬프트](assets/facility-hazards.prompt.txt)

새 게임 컷신은 관찰실 각성 컷신 v3를 재생합니다. 기존 컷 영상과 효과음을 [프레임 묶음과 오디오](assets/intro)로 변환했습니다. 원본 MP4가 있으면 `python tools/pack_intro.py <영상 경로> --ffmpeg <FFmpeg 경로>`로 묶음을 다시 만들 수 있습니다.

## 만화풍 주인공

내장 ImageGen으로 `patient_cartoon.png`를 제작했습니다. 위 두 행은 이동, 아래 두 행은 휘두르기와 투척입니다. 가로 자세는 조준 방향에 맞춰 반전하며, 투척 장면의 날아가는 칼과 휘두르기 궤적은 SDL로 그립니다. 게임용으로 투명 여백과 발 기준선을 정리했습니다. [생성 프롬프트](assets/patient-cartoon.prompt.txt)

## 6주차 격리시설 아트

내장 ImageGen으로 환자복 주인공의 8방향 걷기 두 프레임과 타이틀·복도·기록실·시간 실험실 배경을 제작했습니다. 걷기 스프라이트는 게임에서 발 위치와 투명도가 일정하도록 정리했습니다. 화면 문구는 배경 위에 글꼴로 렌더링하며 소지한 칼과 구르기 잔상도 코드로 표시합니다. [최종 생성 프롬프트](assets/week6-art-prompts.md)

## 각성 개편 기록

소지·투척 칼과 회전 폭탄 표시는 기존 SDL 기본 도형으로 그립니다. 새 비트맵·외부 음원을 추가하지 않으며 각성은 기존 전환·시간 이동 효과음을 사용합니다. 회전 화면은 실제 게임 좌표를 투영한 출력입니다.

## 2026-11-22: 기관총 사수와 관제창

`assets/elite_gunner.png`는 OpenAI 내장 `image_gen` 도구로 제작한 RGBA 투명 시트입니다. 4열×4행이며 앞 8칸은 8방향 대기, 뒤 8칸은 같은 순서의 기관총 발사 자세입니다. 인간 엘리트 군인의 전술복·헬멧·고글·벨트 급탄식 기관총을 표현했습니다. 최종 프롬프트는 [elite_gunner.prompt.txt](assets/elite_gunner.prompt.txt)에 있습니다.

`assets/commander_window.png`는 같은 내장 도구로 제작한 1열×4행 투명 시트입니다. 관제실 창 뒤의 인간 사령관과 정상·균열·심한 균열·파괴 상태를 담았습니다. 최종 프롬프트는 [commander_window.prompt.txt](assets/commander_window.prompt.txt)에 있습니다. 매 타격의 작은 균열과 유리 파편은 게임 코드로 표시합니다.

기관총, 유리 타격·파괴, 레이저 예고·발사 효과음은 `tools/generate_combat_sounds.py`의 파형·잡음 합성으로 제작했습니다. 외부 음원을 사용하지 않습니다.

## 2026-11-22: 유탄병과 보스

`assets/special_enemies.png`는 기존 캐릭터 시트를 화풍 참고로 사용하고 OpenAI 내장 `image_gen` 도구로 제작한 실제 RGBA 투명 스프라이트입니다. 유탄병, 중간보스, 최종보스 각각의 8방향을 담은 4열×6행 시트입니다. 방향은 두 행씩 E·NE·N·NW / W·SW·S·SE 순입니다. 최종 프롬프트는 [special_enemies.prompt.txt](assets/special_enemies.prompt.txt)에 보관합니다.

걷기는 위치에 따른 상하 움직임, 사망은 회전·하강으로 표현하며 기존 플레이어의 걷기·장전·사망 시트는 유지합니다. 폭발·파편·공격 예고는 게임 코드의 기본 그리기로 표시합니다. `grenade.wav`, `explosion.wav`는 [tools/generate_combat_sounds.py](tools/generate_combat_sounds.py)의 사인파·잡음 합성으로 제작했습니다.

## 칼 추적 적

`assets/knife_enemy.png`는 기존 `characters_8dir.png`를 화풍과 시점 참고 자료로 사용하여 OpenAI 내장 `image_gen` 도구로 제작했습니다. 주황색 후드·검은 장비·은색 칼을 갖춘 8방향 × 2달리기 프레임의 4열×4행 알파 투명 시트입니다. 전체 프롬프트는 [knife_enemy.prompt.txt](assets/knife_enemy.prompt.txt)에 보관합니다.

상하체 분리는 기존 시트의 허리 위·아래 영역을 pico2d에서 별도로 그리는 방식입니다. 원본 이미지를 덮어쓰지 않고 상체 조준·장전과 하체 걷기를 합성합니다. 칼 적 사망 시에도 같은 칼 에셋을 유지하며 회전·하강 표현으로 쓰러집니다.

상하 조준의 허리 연결 개선에는 새 비트맵 생성 없이 기존 PNG를 사용합니다. SDL의 텍스처 메시에서 허리 정점은 고정하고 팔·어깨 쪽에 연속적인 변형 가중치를 적용합니다. `docs/connected-aim.png`는 수정된 게임 렌더러의 실제 출력이며, `tools/render_aim.py`로 다시 만들 수 있습니다.

## 모션 에셋

`walk_player.png`, `walk_enemy.png`, `reload_player.png`, `death_both.png`는 기존 `characters_8dir.png`를 정체성과 화풍 참고 자료로 사용하여 OpenAI 내장 `image_gen` 도구로 제작했습니다. 실제 알파 투명도를 유지한 4열×4행 시트입니다. 전체 프롬프트는 [motion_prompts.md](assets/motion_prompts.md)에 있습니다.

걷기 시트는 앞의 8칸이 첫 번째 발걸음, 뒤의 8칸이 반대 발걸음입니다. 장전 시트는 앞의 8칸이 탄창을 꺼내는 자세, 뒤의 8칸이 끼우는 자세입니다. 방향 순서는 모두 E, NE, N, NW, W, SW, S, SE입니다. 사망 시트는 행별로 플레이어 오른쪽·왼쪽, 적 오른쪽·왼쪽이며 열별로 피격·무릎 꺾임·주저앉음·완전한 쓰러짐입니다.

## 2026-11-13: 8방향 캐릭터

`assets/characters_8dir.png`는 OpenAI 내장 `image_gen` 도구로 새로 생성한 실제 알파 투명 PNG입니다. 4열×4행이며 플레이어 8방향과 적 8방향을 담았습니다. 각 캐릭터의 순서는 E, NE, N, NW, W, SW, S, SE입니다. 원본을 재색칠하거나 좌우 반전해 방향을 대신하지 않고 방향별 이미지를 사용합니다.

생성에 사용한 전체 프롬프트는 [characters_8dir.prompt.txt](assets/characters_8dir.prompt.txt)에 보관합니다. 맵의 점선·구역·선반·접힌 종이 모서리는 pico2d 기본 그리기로 표시합니다. 상자와 보급품은 기존 `sprites.png`를 사용합니다.

## 초기 프로토타입 에셋

`assets/sprites.png`는 사용자와 정한 메모지형 게임 콘셉트를 참고해 OpenAI 내장 `image_gen` 도구로 제작했습니다. 실제 알파 투명 배경을 사용하는 3열×2행 시트입니다. 배경·방 테두리·조준선·탄환·UI는 pico2d의 2D 그리기와 텍스트로 표시합니다.

사용 프롬프트:

> Create a GAME SPRITE ATLAS based on the detailed painted cyan hero, coral enemy and yellow crate in the reference. Actual transparent background, no paper, no shadows, no frame, NO text. EXACT uniform grid THREE COLUMNS by TWO ROWS, each equal rectangular cell. Landscape 3:2 image. Each object fully contained and centered in its cell with generous 15% transparent padding, no objects touching cell boundaries. TOP ROW left: full-body cyan-trim dark jacket dark-haired young male player standing holding pistol aimed RIGHT, front/side view. TOP ROW middle: SAME player in a slightly bent-knee ready pose aimed RIGHT (alternate animation). TOP ROW right: full-body charcoal armored enemy with CORAL-red trim and helmet holding pistol aimed LEFT. BOTTOM ROW left: full-body charcoal armored rushing enemy with dark red trim, no gun, leaning forward aimed LEFT. BOTTOM ROW middle: one yellow wooden crate, clean front face with small side/top shading, square, matching reference. BOTTOM ROW right: small neutral-gray ammo supply box with cyan cartridge pictogram but NO letters or numbers. Same polished crisp painterly 2D sprite style, cyan and coral colors, moderately stylized proportions, thick enough silhouettes to read when drawn at 50px height. Very important this is a SPRITE SHEET with actual alpha transparency and NO background at all. All six cells exactly aligned to 3 columns and 2 rows. No weapons or props outside their cell.

`assets/*.wav` 11종은 사인파·잡음과 감쇠를 조합해 직접 합성한 효과음입니다. 외부 음원이나 음악을 사용하지 않습니다. 글꼴은 실행 중 Windows의 맑은 고딕을 읽으며 별도 Windows 글꼴 파일을 배포하지 않습니다.

## 손에 든 칼 스프라이트

`assets/knife_held.png`(26×9 픽셀)는 `tools/make_knife_sprite.py`가 코드로 직접 찍어 만든 픽셀 아트입니다. 외부 이미지나 생성 도구를 쓰지 않았고, 만화풍 주인공에 맞춰 남색 1픽셀 외곽선·은색 칼날·갈색 손잡이로 그렸습니다. 이동 프레임마다 주먹 위치(`main.HAND_POINTS`)에 손잡이를 맞춰 그리며, 던진·떨어진 칼도 같은 스프라이트를 사용합니다.

## 게임 배경음과 추가 효과음

[게임 오디오](assets/audio)의 로비, 탐색, 보스전 배경음과 차원 전환·발걸음·칼·레이저 효과음은 이 게임용으로 직접 합성했습니다. 생성 스크립트는 [generate_game_audio.py](tools/generate_game_audio.py)입니다. 재생에는 pico2d를 사용하며 생성할 때만 NumPy와 FFmpeg가 필요합니다.
