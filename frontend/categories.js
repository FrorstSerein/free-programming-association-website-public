const other = "其他";
export const postCategories = ["学习交流", "竞赛经验", "项目实践", "协会日常", other];
export const resourceCategories = ["课程资料", "算法训练", "项目参考", other];

// The personal feed combines posts and resources. Works always show project posts only.
export const feedCategories = {
  forum: postCategories,
  resources: resourceCategories,
  mine: [other],
  works: [],
};
