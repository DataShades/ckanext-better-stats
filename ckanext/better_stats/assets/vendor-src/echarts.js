// Source of js/vendor/echarts.min.js: `npm run echarts-build`.
//
// A custom ECharts build that exposes the `echarts` global, as the full
// prebuilt bundle does. Register a chart type here before a metric uses it:
// a series of a type left out renders nothing.
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart, RadarChart, TreeChart, TreemapChart } from "echarts/charts";
import {
    AriaComponent,
    AxisPointerComponent,
    CalendarComponent,
    DataZoomComponent,
    DatasetComponent,
    GraphicComponent,
    GridComponent,
    LegendComponent,
    MarkAreaComponent,
    MarkLineComponent,
    MarkPointComponent,
    ParallelComponent,
    PolarComponent,
    RadarComponent,
    SingleAxisComponent,
    TimelineComponent,
    TitleComponent,
    ToolboxComponent,
    TooltipComponent,
    TransformComponent,
    VisualMapComponent,
} from "echarts/components";
import { LabelLayout, UniversalTransition } from "echarts/features";
import { CanvasRenderer, SVGRenderer } from "echarts/renderers";

echarts.use([
    BarChart,
    LineChart,
    PieChart,
    RadarChart,
    TreeChart,
    TreemapChart,
    AriaComponent,
    AxisPointerComponent,
    CalendarComponent,
    DataZoomComponent,
    DatasetComponent,
    GraphicComponent,
    GridComponent,
    LegendComponent,
    MarkAreaComponent,
    MarkLineComponent,
    MarkPointComponent,
    ParallelComponent,
    PolarComponent,
    RadarComponent,
    SingleAxisComponent,
    TimelineComponent,
    TitleComponent,
    ToolboxComponent,
    TooltipComponent,
    TransformComponent,
    VisualMapComponent,
    LabelLayout,
    UniversalTransition,
    CanvasRenderer,
    SVGRenderer,
]);

globalThis.echarts = echarts;
