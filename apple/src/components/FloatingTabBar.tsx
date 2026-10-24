/**
 * 悬浮毛玻璃底部导航栏：
 * - 绝对定位悬浮在屏幕底部，圆角矩形 + BlurView 毛玻璃背景；
 * - 选中项背后有滑动的高亮胶囊，切换 tab 时带弹簧动画；
 * - 图标为 lucide-react-native 矢量图标：未选中为中性灰描边（黑白），选中后填充主题紫并放大上浮。
 */
import { useEffect, useState } from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import type { LayoutChangeEvent, ViewStyle } from 'react-native'
import { BlurView } from 'expo-blur'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type { BottomTabBarProps } from '@react-navigation/bottom-tabs'
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from 'react-native-reanimated'
import { Globe, Moon, User } from 'lucide-react-native'
import type { LucideIcon } from 'lucide-react-native'

/** 导航栏可视高度（不含安全区） */
export const TAB_BAR_HEIGHT = 62
/** 导航栏左右外边距 */
const BAR_MARGIN = 16
/** 导航栏整体圆角 */
const BAR_RADIUS = 26
/** 行内水平/垂直内边距 */
const ROW_PADDING = 6
/** 三个导航之间的间距 */
const TAB_GAP = 8
/** 单个导航高亮块的圆角 */
const PILL_RADIUS = 14
/** 图标基准尺寸 */
const ICON_SIZE = 20

const ACTIVE_COLOR = '#8B5CF6'
/** 未选中为无色相的中性灰（黑白） */
const INACTIVE_COLOR = '#9CA3AF'

/**
 * 三个 tab 对应的 lucide 图标。
 * 选中时用实心填充做出「彩色图标」效果；
 * 地球仪内部有经线，全实心会把线条吞掉，所以填充降低不透明度保留线条。
 */
const TAB_ICONS: Record<string, { Icon: LucideIcon; fillOpacity: number }> = {
  dreams: { Icon: Moon, fillOpacity: 1 },
  community: { Icon: Globe, fillOpacity: 0.32 },
  profile: { Icon: User, fillOpacity: 1 },
}

/** 矢量导航图标：未选中灰色描边，选中后填充主题色 */
function TabIcon({ name, color, focused }: { name: string; color: string; focused: boolean }) {
  const config = TAB_ICONS[name]
  if (!config) return null
  const { Icon, fillOpacity } = config
  return (
    <Icon
      size={ICON_SIZE}
      color={color}
      strokeWidth={1.8}
      fill={focused ? color : 'none'}
      fillOpacity={focused ? fillOpacity : 1}
    />
  )
}

/** 单个 tab 按钮：选中时图标放大上浮、转为主题色 */
function TabButton({
  focused,
  icon,
  label,
  onPress,
  onLongPress,
}: {
  focused: boolean
  icon: string
  label: string
  onPress: () => void
  onLongPress: () => void
}) {
  const scale = useSharedValue(focused ? 1.12 : 1)
  const lift = useSharedValue(focused ? -2 : 0)

  useEffect(() => {
    scale.value = withSpring(focused ? 1.12 : 1, { damping: 12, stiffness: 220, mass: 0.6 })
    lift.value = withTiming(focused ? -2 : 0, { duration: 200 })
  }, [focused, scale, lift])

  const iconStyle = useAnimatedStyle(() => ({
    transform: [{ scale: scale.value }, { translateY: lift.value }],
  }))

  const color = focused ? ACTIVE_COLOR : INACTIVE_COLOR

  return (
    <Pressable
      style={styles.tabButton}
      onPress={onPress}
      onLongPress={onLongPress}
      accessibilityRole="tab"
      accessibilityState={{ selected: focused }}
      accessibilityLabel={label}
    >
      <Animated.View style={iconStyle}>
        <TabIcon name={icon} color={color} focused={focused} />
      </Animated.View>
      <Text numberOfLines={1} style={[styles.label, { color }]}>
        {label}
      </Text>
    </Pressable>
  )
}

export default function FloatingTabBar({ state, descriptors, navigation }: BottomTabBarProps) {
  const insets = useSafeAreaInsets()
  const [rowWidth, setRowWidth] = useState(0)

  // `href: null` 的路由被 expo-router 标记为 display:none，这里同样过滤掉，
  // 避免为隐藏的「记录梦境」页预留位置
  const routes = state.routes.filter((route) => {
    const style = StyleSheet.flatten(
      descriptors[route.key].options.tabBarItemStyle,
    ) as ViewStyle | undefined
    return style?.display !== 'none'
  })

  const focusedRoute = state.routes[state.index]
  // -1 表示当前停在隐藏路由（如「记录梦境」页），此时不高亮任何 tab
  const rawIndex = routes.findIndex((route) => route.key === focusedRoute.key)
  const activeIndex = Math.max(0, rawIndex)
  const tabWidth = Math.max(
    (rowWidth - ROW_PADDING * 2 - TAB_GAP * (routes.length - 1)) / (routes.length || 1),
    0,
  )

  const indicatorX = useSharedValue(0)
  const indicatorWidth = useSharedValue(0)

  useEffect(() => {
    if (rowWidth === 0 || rawIndex < 0) return
    indicatorX.value = withSpring(activeIndex * (tabWidth + TAB_GAP), {
      damping: 18,
      stiffness: 200,
      mass: 0.7,
    })
    indicatorWidth.value = withTiming(tabWidth, { duration: 220 })
  }, [activeIndex, rawIndex, tabWidth, rowWidth, indicatorX, indicatorWidth])

  const indicatorStyle = useAnimatedStyle(() => ({
    width: indicatorWidth.value,
    transform: [{ translateX: indicatorX.value }],
  }))

  const onRowLayout = (e: LayoutChangeEvent) => setRowWidth(e.nativeEvent.layout.width)

  const bottomOffset = Math.max(insets.bottom, 10) + 6

  return (
    <View
      pointerEvents="box-none"
      style={[styles.wrapper, { paddingBottom: bottomOffset, paddingHorizontal: BAR_MARGIN }]}
    >
      <View style={styles.shadow}>
        <View style={styles.bar}>
          {/** 毛玻璃背景：深色基调 + 半透明蒙层，保证深色主题下文字可读。
              Android 需显式指定 blurMethod 才有真实模糊，否则退化为半透明底色 */}
          <BlurView
            intensity={50}
            tint="dark"
            experimentalBlurMethod="dimezisBlurView"
            style={StyleSheet.absoluteFill}
          />
          <View style={[StyleSheet.absoluteFill, styles.tint]} />

          <View style={styles.row} onLayout={onRowLayout}>
            {rowWidth > 0 && rawIndex >= 0 && (
              <Animated.View pointerEvents="none" style={[styles.indicator, indicatorStyle]} />
            )}
            {routes.map((route) => {
              const { options } = descriptors[route.key]
              const focused = route.key === focusedRoute.key
              const label = options.tabBarLabel ?? options.title ?? route.name
              const onPress = () => {
                const event = navigation.emit({
                  type: 'tabPress',
                  target: route.key,
                  canPreventDefault: true,
                })
                if (!focused && !event.defaultPrevented) {
                  navigation.navigate(route.name, route.params)
                }
              }
              const onLongPress = () => {
                navigation.emit({ type: 'tabLongPress', target: route.key })
              }
              return (
                <TabButton
                  key={route.key}
                  focused={focused}
                  icon={route.name}
                  label={typeof label === 'string' ? label : route.name}
                  onPress={onPress}
                  onLongPress={onLongPress}
                />
              )
            })}
          </View>
        </View>
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  wrapper: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
  },
  // iOS 阴影单独一层，避免被内层的 overflow:hidden 裁掉
  shadow: {
    borderRadius: BAR_RADIUS,
    shadowColor: '#000',
    shadowOpacity: 0.35,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 8 },
  },
  bar: {
    height: TAB_BAR_HEIGHT,
    borderRadius: BAR_RADIUS,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.14)',
    elevation: 12,
  },
  tint: {
    backgroundColor: 'rgba(22, 33, 62, 0.45)',
  },
  row: {
    flex: 1,
    flexDirection: 'row',
    gap: TAB_GAP,
    paddingHorizontal: ROW_PADDING,
    paddingVertical: ROW_PADDING,
  },
  indicator: {
    position: 'absolute',
    left: ROW_PADDING,
    top: ROW_PADDING,
    bottom: ROW_PADDING,
    borderRadius: PILL_RADIUS,
    backgroundColor: 'rgba(139, 92, 246, 0.22)',
    borderWidth: 1,
    borderColor: 'rgba(139, 92, 246, 0.35)',
  },
  tabButton: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  label: {
    fontSize: 11,
    fontWeight: '600',
    marginTop: 2,
  },
})
